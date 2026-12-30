import { t, locale } from "./i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { CloudDownload } from "lucide-react";
import { Dialog } from "./TunnelActions";

type Result = {
  ok: boolean;
  enabled?: boolean;
  version?: string | null;
  failed?: boolean;
  lastCheck?: number;
  nextCheck?: number;
};
type Request = (
  command: string,
  args?: Record<string, unknown>
) => Promise<Result>;

export function useUpdates(request: Request | undefined, onExit: () => void) {
  const [status, setStatus] = useState<Result>();
  const [later, setLater] = useState("");
  const [confirm, setConfirm] = useState("");
  const [checking, setChecking] = useState(false);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const reading = useRef(false);
  const read = useCallback(
    async (check?: "manual" | "focus") => {
      if (!request || reading.current) return;
      reading.current = true;
      if (check === "manual") setChecking(true);
      try {
        const result = await request("updateStatus", check ? { check } : {});
        if (!result.ok) throw new Error();
        setStatus(result);
      } catch {
        setStatus((previous) => ({ ...previous, ok: false, failed: true }));
      } finally {
        reading.current = false;
        setChecking(false);
      }
    },
    [request]
  );

  useEffect(() => {
    if (!request) return;
    void read();
    const focus = () => {
      if (!document.hidden) void read("focus");
    };
    window.addEventListener("focus", focus);
    document.addEventListener("visibilitychange", focus);
    const timer = setInterval(() => void read(), 30000);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", focus);
      document.removeEventListener("visibilitychange", focus);
    };
  }, [request, read]);

  const version = status?.version || "";
  const open = () => {
    setFailed(false);
    setConfirm(version);
  };
  async function restart() {
    if (!request || !confirm || confirm !== version || pending) return;
    setPending(true);
    try {
      const result = await request("restartUpdate", {
        version: confirm,
        confirm: true,
      });
      if (result.ok) {
        sessionStorage.removeItem("tnlx-session");
        onExit();
        return;
      }
    } catch {
      // The local session may have closed before the reply arrived.
    }
    setPending(false);
    setFailed(true);
  }
  return {
    status,
    version,
    checking,
    pending,
    failed,
    open,
    restart,
    check: () => void read("manual"),
    confirming: !!version && version === confirm,
    close: () => {
      if (!pending) setConfirm("");
    },
    deferred: version === later,
    defer: () => setLater(version),
  };
}

export type Updates = ReturnType<typeof useUpdates>;
type Props = { updates: Updates; busy: boolean };

export function UpdateButton({ updates, busy }: Props) {
  if (!updates.version) return null;
  const title = t("Update to version ") + updates.version;
  return (
    <button
      className="brand-update"
      title={title}
      aria-label={title}
      disabled={busy || updates.pending}
      onClick={updates.open}
    >
      {t("Update")}
    </button>
  );
}

const time = (seconds: number) =>
  new Date(seconds * 1000).toLocaleTimeString(locale, {
    hour: "2-digit",
    minute: "2-digit",
  });

export function UpdateSettings({
  updates,
  busy,
  close,
}: Props & { close: () => void }) {
  const { status, version, checking } = updates;
  return (
    <>
      <p className="advice">
        {t("Checks every 15 minutes and when you return after at least 5 minutes since the last check.")}
      </p>
      {status?.lastCheck != null && (
        <p className="update-times">
          <span>{t("Last checked at")} {time(status.lastCheck)}</span>
          {status.nextCheck != null && (
            <span>{t("Next check at")} {time(status.nextCheck)}</span>
          )}
        </p>
      )}
      <div role="status">
        {checking
          ? t("Checking signature and version…")
          : status?.failed
          ? t("Could not check the latest release. Try again.")
          : !version && status?.lastCheck
          ? t("Up to date.")
          : null}
        {version && <p>{t("Version")} {version} {t("verified and ready to install.")}</p>}
      </div>
      <div className="update-controls">
        <button
          type="button"
          className="action"
          disabled={busy || checking}
          onClick={updates.check}
        >
          {t("Check version")}
        </button>
        {version && (
          <button
            type="button"
            className="metal"
            disabled={busy || checking}
            onClick={() => {
              close();
              updates.open();
            }}
          >
            {t("Update now")}
          </button>
        )}
      </div>
    </>
  );
}

export function UpdateNotice({
  updates,
  active,
  busy,
  hidden,
}: Props & { active: number; hidden: boolean }) {
  const { version, pending } = updates;
  if (!version) return null;
  if (updates.confirming)
    return (
      <Dialog
        title={t("Update to TN-LX ") + version}
        close={updates.close}
        action={pending ? t("Restarting") : t("Confirm restart")}
        onAction={updates.restart}
        disabled={busy || pending}
      >
        {!!active && (
          <p className="warning">
            {active === 1
              ? t("1 tunnel is active.")
              : t("There are ") + active + t(" active tunnels.")}
          </p>
        )}
        <p>
          {t("The session will restart in a new tab. Save your work before continuing.")}
        </p>
        {updates.failed && (
          <p role="alert">
            {t("Could not confirm restart. Check the version again or reopen with the launcher.")}
          </p>
        )}
      </Dialog>
    );
  if (hidden || updates.deferred) return null;
  return (
    <section
      className="message update-notice"
      aria-label={t("Update available")}
    >
      <CloudDownload size={22} aria-hidden />
      <div role="status">
        <strong>TN-LX {version} {t("available")}</strong>
        <div>
          {t("Update verified. Install now or at next launch.")}
        </div>
      </div>
      <button onClick={updates.defer}>{t("Later")}</button>
      <button className="metal" disabled={busy} onClick={updates.open}>
        {t("Update now")}
      </button>
    </section>
  );
}
