import { t, locale } from "./i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { labels } from "./TunnelList";
import {
  choose,
  describe,
  diagnose,
  operate,
  snapshot,
  type Operation,
  type Result,
  type Snapshot,
  type Target,
} from "./engine";

export function useTunnels() {
  const [catalog, setCatalog] = useState<Snapshot>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [updated, setUpdated] = useState("");
  const [events, setEvents] = useState<string[]>([]);
  const [progress, setProgress] = useState<{
    total: number;
    done: number;
    cancelled: boolean;
  }>();
  const cancel = useRef(false);
  const cancelBatch = () => {
    cancel.current = true;
    setProgress((p) => p && { ...p, cancelled: true });
  };
  const active = useRef(false);
  const poll = useRef<Promise<void> | null>(null);
  const current = useRef<Snapshot | undefined>(undefined);
  const failed = useRef(false);
  const pending = useRef(false);
  const apply = useCallback((value: Snapshot) => {
    const prev = current.current;
    const lines = [...(value.events ?? [])];
    if (prev?.revision === value.revision) {
      for (const row of value.rows) {
        const old = prev.rows.find(
          (r) => r.group === row.group && r.service === row.service,
        );
        if (old && old.state !== row.state)
          lines.push(
            row.group + " / " + row.service + ". " + labels()[row.state],
          );
      }
    } else if (prev) lines.push(t("Configuration updated to ") + value.source);
    if (lines.length)
      setEvents((previous) =>
        [
          ...lines.map(
            (line) => new Date().toLocaleTimeString(locale) + "  " + line,
          ),
          ...previous,
        ].slice(0, 100),
      );
    current.current = value;
    setCatalog(value);
    setUpdated(new Date().toLocaleTimeString(locale));
    failed.current = false;
    setError("");
  }, []);
  const fail = useCallback((code: unknown) => {
    failed.current = true;
    setError(describe(code));
  }, []);
  const refresh = useCallback(
    async (manual = false) => {
      if (active.current || poll.current) {
        pending.current = true;
        return;
      }
      if (failed.current && !manual) return;
      poll.current = snapshot(
        manual ? undefined : current.current?.revision,
      ).then(apply, fail);
      try {
        await poll.current;
      } finally {
        poll.current = null;
        if (pending.current) {
          pending.current = false;
          void refresh();
        }
      }
    },
    [apply, fail],
  );
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const configuredInterval = catalog?.settings?.refresh_interval ?? 8;
  const interval = catalog?.assisted
    ? Math.min(2, configuredInterval)
    : configuredInterval;
  const pause = catalog?.settings?.pause_on_blur ?? true;
  useEffect(() => {
    const focus = () => {
      if (!pause || !document.hidden) void refresh();
    };
    const timer = setInterval(focus, interval * 1000);
    window.addEventListener("focus", focus);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", focus);
    };
  }, [refresh, interval, pause]);
  async function exclusive(run: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    try {
      if (poll.current) await poll.current;
      await run();
    } catch (e) {
      if (e !== "cancelled") fail(e);
    } finally {
      active.current = false;
      setBusy(false);
      if (pending.current) {
        pending.current = false;
        void refresh();
      }
    }
  }
  function select(kind: "profile" | "csv", done: () => void) {
    void exclusive(async () => {
      apply(await choose(kind));
      done();
    });
  }
  function checkConfig(
    show: (value: Awaited<ReturnType<typeof diagnose>>["checks"]) => void,
  ) {
    void exclusive(async () => show((await diagnose()).checks));
  }
  function act(
    op: Operation,
    revision: string,
    rows: Target[],
    show: (items: Result[]) => void,
  ) {
    if (error || !catalog || catalog.revision !== revision) {
      fail("stale");
      return;
    }
    void exclusive(async () => {
      const latest = current.current;
      if (
        failed.current ||
        !latest ||
        latest.revision !== revision ||
        rows.some((t) => {
          const matches = (r: Target) =>
            r.group === t.group && r.service === t.service;
          const before = catalog.rows.find(matches),
            after = latest.rows.find(matches);
          return (
            !before ||
            !after ||
            before.state !== after.state ||
            before.reconnecting !== after.reconnecting ||
            before.instance !== after.instance ||
            before.external !== after.external
          );
        })
      )
        throw "stale";
      const results: Result[] = [];
      cancel.current = false;
      try {
        for (let i = 0; i < rows.length; i += 4) {
          if (cancel.current) {
            results.push(
              ...rows.slice(i).map(({ service, group }) => ({
                service,
                group,
                action: "skipped",
                reason: "cancelled",
              })),
            );
            break;
          }
          if (rows.length > 4)
            setProgress({ total: rows.length, done: i, cancelled: false });
          const part = rows.slice(i, i + 4);
          try {
            const batch = await operate(op, revision, part);
            results.push(...batch.results);
          } catch (error) {
            if (!results.length) throw error;
            results.push(
              ...part.map(({ group, service }) => ({
                group,
                service,
                action: "unknown",
                reason: error === "stale" ? "stale" : "uncertain",
              })),
            );
            cancel.current = true;
          }
        }
      } finally {
        setProgress(undefined);
      }
      const now = new Date().toLocaleTimeString(locale);
      const lines = results.map(
        (r) => now + "  " + r.group + " / " + r.service + ". " + outcome(r),
      );
      setEvents((previous) => [...lines, ...previous].slice(0, 100));
      show(results);
      apply(await snapshot());
    });
  }
  return {
    exclusive,
    apply,
    catalog,
    progress,
    cancelBatch,
    busy,
    error,
    updated,
    events,
    clear: () => setEvents([]),
    refresh,
    select,
    checkConfig,
    act,
  };
}
export const outcome = (r: Result) =>
  r.reason
    ? t(describe(r.reason))
    : ((
        {
          started: t("Start requested"),
          stopped: t("Disconnected"),
          reachable:
            t("TCP port reachable") +
            (r.latency_ms !== undefined ? " (" + r.latency_ms + " ms)" : ""),
          noop: t("No change"),
          failed: t("Failed"),
          skipped: t("Skipped"),
        } as Record<string, string>
      )[r.action] ?? t("Unknown result"));
