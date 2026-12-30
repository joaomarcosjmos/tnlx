import { t } from "./i18n";
import React, { useEffect, useRef } from "react";
import type { Target, Operation, Result, Tunnel, Checks } from "./engine";
import { LocalAddress, type AddressFormat } from "./LocalAddress";
import { canCopyAddress, describe } from "./engine";
import { outcome } from "./useTunnels";
import { labels } from "./TunnelList";

export type Panel =
  | { type: "source" | "activity" | "exit" }
  | { type: "detail"; row: Tunnel }
  | {
      type: "address";
      row: Tunnel;
      revision: string;
      initial?: AddressFormat;
      remember: (value: AddressFormat) => void;
    }
  | { type: "diagnostics"; checks: Checks }
  | {
      type: "confirm";
      targets: Tunnel[];
      revision: string;
      op: "up" | "down" | "restart";
      hidden: number;
    }
  | { type: "results"; items: Result[]; op: Operation; revision: string };

export function Dialog({
  title,
  children,
  close,
  action,
  onAction,
  disabled,
  back,
}: {
  title: string;
  children: React.ReactNode;
  close: () => void;
  action?: string;
  onAction?: () => void;
  disabled?: boolean;
  back?: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!,
      previous = document.activeElement;
    el.showModal();
    el.querySelector<HTMLButtonElement>("#cancel")?.focus();
    return () => {
      el.close();
      if (previous instanceof HTMLElement && previous.isConnected)
        previous.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby="modal-title"
      onCancel={(ev) => {
        ev.preventDefault();
        close();
      }}
    >
      <h2 id="modal-title">{title}</h2>
      <div id="detail">{children}</div>
      <div id="buttons" className="row">
        {back && (
          <button className="action back" onClick={back}>
            {t("Back to management")}
          </button>
        )}
        <button id="cancel" className="action" onClick={close}>
          {action ? t("Cancel") : t("Close")}
        </button>
        {action && (
          <button className="metal" disabled={disabled} onClick={onAction}>
            {action}
          </button>
        )}
      </div>
    </dialog>
  );
}

export function TunnelActions({
  panel,
  edit,
  close,
  run,
  revision,
  rows,
  busy,
  retry,
  events,
  clear,
  select,
  exit,
}: {
  panel: Panel;
  edit: (row: Tunnel, portFix?: boolean) => void;
  close: () => void;
  run: (op: Operation, rev: string, targets: Target[]) => void;
  revision: string;
  rows: Tunnel[];
  busy: boolean;
  retry: (op: Operation, rows: Tunnel[]) => void;
  events: string[];
  clear: () => void;
  select: (kind: "profile" | "csv") => void;
  exit: () => void;
}) {
  if (panel.type === "source")
    return (
      <Dialog title={t("Configuration source")} close={close}>
        <p>
          {t("Your choice applies to this session. Choosing a CSV keeps your SSH profile. A profile folder uses app_config.json and the configured CSV or tuneis.csv.")}
        </p>
        <div className="sourceActions">
          <button
            className="action"
            disabled={busy}
            onClick={() => select("csv")}
          >
            {t("Choose CSV")}
          </button>
          <button
            className="action"
            disabled={busy}
            onClick={() => select("profile")}
          >
            {t("Choose profile")}
          </button>
        </div>
      </Dialog>
    );
  if (panel.type === "activity")
    return (
      <Dialog
        title={t("Session activity")}
        close={close}
        action={events.length ? t("Clear history") : undefined}
        onAction={clear}
      >
        {!events.length
          ? t("No activity this session.")
          : events.map((e, i) => <div key={i}>{e}</div>)}
      </Dialog>
    );
  if (panel.type === "exit")
    return (
      <Dialog
        title={t("Exit TN-LX Desktop?")}
        close={close}
        action={t("Exit")}
        onAction={exit}
        disabled={busy}
      >
        <p>
          {revision
            ? rows.filter((r) => r.state === "up").length +
              t(" active connections at last check.")
            : t("Connection status unavailable.")}{" "}
          {t("Closing the window keeps tunnels running.")}
        </p>
      </Dialog>
    );
  if (panel.type === "diagnostics") {
    const names = {
      binary: t("OpenSSH client"),
      host: t("SSH server configured"),
      identity: t("Identity file"),
      ports: t("Unique ports"),
      csv: t("Catalog rows"),
    };
    return (
      <Dialog title={t("Local diagnostics")} close={close}>
        <p>
          {t("These checks run locally. Open service details to test a TCP port.")}
        </p>
        {(Object.keys(names) as (keyof Checks)[]).map((k) => (
          <div className="row" key={k}>
            {names[k]}
            <span className={!panel.checks[k] ? "warning" : ""}>
              {panel.checks[k] ? "OK" : t("Check")}
            </span>
          </div>
        ))}
      </Dialog>
    );
  }
  if (panel.type === "address") {
    const { row, initial, remember } = panel;
    const valid =
      revision === panel.revision &&
      rows.some(
        (r) =>
          r.group === row.group &&
          r.service === row.service &&
          r.state === row.state &&
          r.instance === row.instance &&
          r.local_port === row.local_port &&
          canCopyAddress(r),
      );
    return (
      <Dialog title={t("Local address")} close={close}>
        {valid ? (
          <LocalAddress
            row={row}
            initial={initial}
            remember={remember}
            revision={revision}
            busy={busy}
          />
        ) : (
          <p role="alert">
            {t("Connection changed. Close this window and check tunnel status.")}
          </p>
        )}
      </Dialog>
    );
  }
  if (panel.type === "detail") {
    const r = panel.row;
    const current = rows.find(
      (x) =>
        x.group === r.group &&
        x.service === r.service &&
        x.local_port === r.local_port &&
        x.remote_ip === r.remote_ip &&
        x.remote_port === r.remote_port,
    );
    const status = current?.state ?? "unknown";
    return (
      <Dialog
        title={r.group + " / " + r.service}
        close={close}
        action={
          ["up", "down"].includes(status) ? t("Test TCP port") : undefined
        }
        disabled={busy || !revision}
        onAction={() => run("check", revision, [r])}
      >
        <p>
          {current?.external
            ? t("External")
            : current?.starting
              ? t("Connecting")
              : current?.unverified
                ? t("Unconfirmed")
                : labels()[status]}{" "}
          ({r.origin === "local" ? t("local overlay") : t("Shared CSV")})
        </p>
        <dl className="endpoints">
          <dt>{t("Local address")}</dt>
          <dd>127.0.0.1:{r.local_port}</dd>
          <dt>{t("Remote destination")}</dt>
          <dd>
            {r.remote_ip}:{r.remote_port}
          </dd>
        </dl>
        <p>
          {current?.external
            ? t("An SSH forward already exists for this destination on port {0}. You can test it here. Close it in the application that started it.", r.local_port)
            : current?.starting
              ? t("Waiting for the local port to open.")
              : current?.unverified
                ? t("Could not confirm a local listener.")
                : status === "up"
                  ? t("SSH forwarding detected. Port availability is checked separately.")
                  : status === "down"
                    ? t("No SSH forwarding detected.")
                    : status === "conflict"
                      ? current?.port_issue === "duplicate"
                        ? t("Port {0} is also configured for {1}. Choose a different port for this service.", r.local_port, current.port_peer)
                        : current?.port_issue === "ssh"
                          ? t("Port {0} is already assigned to another SSH forward.", r.local_port)
                          : t("Port {0} is in use or reserved by the system.", r.local_port)
                      : t(describe(status))}
        </p>
        {current && status === "conflict" && (
          <>
            <p>
              {t("This change applies only to this computer and preserves existing connections.")}
            </p>
            <button
              className="action"
              disabled={busy || !revision}
              onClick={() => edit(current, true)}
            >
              {current.suggested_port
                ? t("Use port ") + current.suggested_port
                : t("Choose another port")}
            </button>
          </>
        )}
        {current && (
          <button
            className="action"
            disabled={busy || !revision}
            aria-label={t("Edit ") + r.service + " " + r.group}
            onClick={() => edit(current)}
          >
            {t("Edit tunnel")}
          </button>
        )}
      </Dialog>
    );
  }
  if (panel.type === "confirm") {
    const { op, targets, hidden } = panel;
    const text =
      (op === "up" ? t("Connect ") : op === "restart" ? t("Restart ") : t("Disconnect ")) +
      targets.length +
      (targets.length === 1 ? t(" tunnel") : t(" tunnels"));
    const stale =
      panel.revision !== revision ||
      targets.some(
        (t) =>
          !rows.some(
            (r) =>
              r.group === t.group &&
              r.service === t.service &&
              r.state === t.state &&
              r.reconnecting === t.reconnecting &&
              r.instance === t.instance &&
              r.external === t.external,
          ),
      );
    return (
      <Dialog
        title={text + "?"}
        close={close}
        action={text}
        onAction={() => run(op, panel.revision, targets)}
        disabled={busy || stale}
      >
        {stale && (
          <p role="alert">{t("Selection changed. Cancel and review again.")}</p>
        )}
        {targets.some((t) =>
          /(^|[^a-z])(prd|prod|production|produção)([^a-z]|$)/i.test(t.group),
        ) && (
          <p className="warning">
            {t("Includes production services. Check the environment and destinations.")}
          </p>
        )}
        {op === "restart" && (
          <p className="warning">
            {t("Reload configuration and temporarily interrupt these connections. Reconnecting may fail.")}
          </p>
        )}
        {op !== "up" && (
          <p>{t("This can also disconnect tunnels started from the CLI.")}</p>
        )}
        {hidden > 0 && (
          <p className="warning">
            {hidden} {t("service(s) hidden by filters.")}
          </p>
        )}
        {targets.map((r, i) => (
          <div key={i}>
            <b>
              {r.group} / {r.service}
            </b>
            <br />
            {t("Local port")} {r.local_port}{t(", destination")} {r.remote_ip}:{r.remote_port}
            {r.reconnecting ? t(". Cancel reconnection") : ""}
          </div>
        ))}
      </Dialog>
    );
  }
  if (panel.type === "results") {
    const failed = rows.filter(
      (r) =>
        panel.items.some(
          (t) =>
            t.action === "failed" &&
            t.group === r.group &&
            t.service === r.service,
        ) &&
        (panel.op === "check" ||
          r.state === (panel.op === "up" ? "down" : "up")),
    );
    return (
      <Dialog
        title={panel.op === "check" ? t("TCP test") : t("Results by service")}
        close={close}
        action={
          failed.length && panel.revision === revision
            ? t("Retry failed")
            : undefined
        }
        disabled={busy}
        onAction={() => retry(panel.op, failed)}
      >
        {panel.items.map((r, i) => (
          <div key={i}>
            {r.group} / {r.service}. {outcome(r)}
          </div>
        ))}
      </Dialog>
    );
  }
  return null;
}
