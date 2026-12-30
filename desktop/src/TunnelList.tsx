import { t } from "./i18n";
import React from "react";
import {
  Copy,
  Globe,
  Link2,
  Plug,
  Unplug,
  Database,
  Layers,
  Server,
  ChartColumn,
  CodeXml,
} from "lucide-react";
import { type Status, type Tunnel, key, canCopyAddress } from "./engine";

export const labels = (): Record<Status, string> => ({
  up: t("Active"),
  down: t("Inactive"),
  conflict: t("Conflict"),
  invalid: t("Invalid"),
  unknown: t("Unavailable"),
});
const actions = (): Record<Status, string> => ({
  up: t("Disconnect"),
  down: t("Connect"),
  conflict: t("View details"),
  invalid: t("View details"),
  unknown: t("View details"),
});
function serviceIcon(name: string) {
  if (/postgres|mysql|mongo|sql|db/i.test(name)) return Database;
  if (/grafana|metrics|kibana/i.test(name)) return ChartColumn;
  if (/jenkins|git|api/i.test(name)) return CodeXml;
  if (/redis|cache/i.test(name)) return Layers;
  return Server;
}
export function TunnelList({
  rows,
  locked,
  detail,
  confirm,
  copy,
  address,
  clear,
  selected,
  toggle,
  grouped,
}: {
  selected: Set<string>;
  toggle: (items: Tunnel[], checked: boolean) => void;
  grouped: boolean;
  rows: Tunnel[];
  locked: boolean;
  detail: (row: Tunnel) => void;
  confirm: (row: Tunnel) => void;
  copy: (value: string, format: "port" | "url") => void;
  address: (row: Tunnel) => void;
  clear: () => void;
}) {
  return (
    <div className="scroller">
      <table aria-label={t("SSH services")}>
        <thead>
          <tr>
            {[
              t("Service"),
              ...(grouped ? [] : [t("Environment")]),
              t("Local port"),

              t("Status"),
              t("Action"),
            ].map((s) => (
              <th
                className={
                  s === t("Environment") ? "group" : s === t("Local port") ? "port" : ""
                }
                key={s}
              >
                {s === t("Service") && (
                  <input
                    type="checkbox"
                    aria-label={t("Select visible rows")}
                    ref={(el) => {
                      if (el)
                        el.indeterminate =
                          rows.some((r) => selected.has(key(r))) &&
                          !rows.every((r) => selected.has(key(r)));
                    }}
                    disabled={!rows.length || locked}
                    checked={
                      !!rows.length && rows.every((r) => selected.has(key(r)))
                    }
                    onChange={(e) => toggle(rows, e.target.checked)}
                  />
                )}
                {s}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {!rows.length && (
            <tr>
              <td className="empty" colSpan={grouped ? 4 : 5}>
                <span>{t("No results")}</span>{" "}
                <button onClick={clear}>{t("Clear filters")}</button>
              </td>
            </tr>
          )}
          {rows.map((r, i) => {
            const Icon = serviceIcon(r.service),
              action = r.external
                ? t("Details")
                : r.state === "conflict"
                  ? t("Resolve")
                  : r.reconnecting
                    ? t("Cancel")
                    : actions()[r.state],
              canAct = !r.external && ["up", "down"].includes(r.state);
            const httpUrl = canCopyAddress(r)
              ? "http://localhost:" + r.local_port
              : null;
            return (
              <tr key={key(r) + (r.state === "invalid" ? i : "")}>
                <td>
                  <input
                    type="checkbox"
                    aria-label={t("Select ") + r.service + " " + r.group}
                    checked={selected.has(key(r))}
                    disabled={locked}
                    onChange={(e) => toggle([r], e.target.checked)}
                  />
                  <button
                    className="detail-link"
                    title={t("Details and editing")}
                    onClick={(e) =>
                      e.ctrlKey || e.metaKey
                        ? toggle([r], !selected.has(key(r)))
                        : detail(r)
                    }
                  >
                    <span className="service">
                      <i>
                        <Icon size={17} />
                      </i>
                      <span>
                        {r.service || t("Unnamed service")}
                        {!grouped && <small>{r.group}</small>}
                      </span>
                    </span>
                  </button>
                  {httpUrl && (
                    <button
                      className="tunnel-address"
                      disabled={locked}
                      aria-label={t("Address for ") + r.service + " " + r.group}
                      title={t("Choose host and port, HTTP or HTTPS")}
                      onClick={() => address(r)}
                    >
                      <Link2 size={16} />
                    </button>
                  )}
                </td>
                {!grouped && (
                  <td className="group">{r.group || t("No group")}</td>
                )}
                <td className="port">
                  <button
                    className="copy"
                    aria-label={t("Copy port ") + r.local_port}
                    title={t("Copy port only")}
                    onClick={() => copy(r.local_port, "port")}
                  >
                    {r.local_port || "?"}
                    <Copy size={13} />
                  </button>
                  {httpUrl && (
                    <button
                      className="copy-url"
                      title={t("Copy ") + httpUrl}
                      aria-label={t("Copy URL ") + httpUrl}
                      onClick={() => copy(httpUrl, "url")}
                    >
                      <Globe size={15} />
                    </button>
                  )}
                </td>
                <td>
                  <span
                    className={
                      "state " +
                      (r.external ||
                      r.starting ||
                      r.unverified ||
                      r.reconnecting
                        ? "pending"
                        : r.state)
                    }
                  >
                    {r.external
                      ? t("External")
                      : r.starting
                        ? t("Connecting")
                        : r.unverified
                          ? t("Unconfirmed")
                          : r.reconnecting
                            ? t("Reconnecting")
                            : labels()[r.state]}
                  </span>
                </td>
                <td>
                  <button
                    aria-label={[action, r.service, r.group].join(" ")}
                    disabled={locked && canAct}
                    className={
                      "action " + (r.state === "down" ? "connect" : "")
                    }
                    onClick={() => (canAct ? confirm(r) : detail(r))}
                  >
                    {canAct &&
                      !r.reconnecting &&
                      (r.state === "down" ? (
                        <Plug size={14} />
                      ) : (
                        <Unplug size={14} />
                      ))}
                    {action}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
