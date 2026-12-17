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

export const labels: Record<Status, string> = {
  up: "Ativo",
  down: "Inativo",
  conflict: "Conflito",
  invalid: "Inválido",
  unknown: "Indisponível",
};
const actions: Record<Status, string> = {
  up: "Desligar",
  down: "Ligar",
  conflict: "Ver detalhe",
  invalid: "Ver detalhe",
  unknown: "Ver detalhe",
};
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
      <table aria-label="Serviços SSH">
        <thead>
          <tr>
            {[
              "Serviço",
              ...(grouped ? [] : ["Ambiente"]),
              "Porta local",

              "Estado",
              "Ação",
            ].map((s) => (
              <th
                className={
                  s === "Ambiente" ? "group" : s === "Porta local" ? "port" : ""
                }
                key={s}
              >
                {s === "Serviço" && (
                  <input
                    type="checkbox"
                    aria-label="Selecionar visíveis"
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
                <span>Sem resultados</span>{" "}
                <button onClick={clear}>Limpar filtros</button>
              </td>
            </tr>
          )}
          {rows.map((r, i) => {
            const Icon = serviceIcon(r.service),
              action = r.external
                ? "Detalhes"
                : r.state === "conflict"
                  ? "Resolver"
                  : r.reconnecting
                    ? "Cancelar"
                    : actions[r.state],
              canAct = !r.external && ["up", "down"].includes(r.state);
            const httpUrl = canCopyAddress(r)
              ? "http://localhost:" + r.local_port
              : null;
            return (
              <tr key={key(r) + (r.state === "invalid" ? i : "")}>
                <td>
                  <input
                    type="checkbox"
                    aria-label={"Selecionar " + r.service + " " + r.group}
                    checked={selected.has(key(r))}
                    disabled={locked}
                    onChange={(e) => toggle([r], e.target.checked)}
                  />
                  <button
                    className="detail-link"
                    title="Detalhes e edição"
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
                        {r.service || "Sem serviço"}
                        {!grouped && <small>{r.group}</small>}
                      </span>
                    </span>
                  </button>
                  {httpUrl && (
                    <button
                      className="tunnel-address"
                      disabled={locked}
                      aria-label={"Endereço de " + r.service + " " + r.group}
                      title="Escolher host e porta, HTTP ou HTTPS"
                      onClick={() => address(r)}
                    >
                      <Link2 size={16} />
                    </button>
                  )}
                </td>
                {!grouped && (
                  <td className="group">{r.group || "Sem grupo"}</td>
                )}
                <td className="port">
                  <button
                    className="copy"
                    aria-label={"Copiar porta " + r.local_port}
                    title="Copiar apenas a porta"
                    onClick={() => copy(r.local_port, "port")}
                  >
                    {r.local_port || "?"}
                    <Copy size={13} />
                  </button>
                  {httpUrl && (
                    <button
                      className="copy-url"
                      title={"Copiar " + httpUrl}
                      aria-label={"Copiar URL " + httpUrl}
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
                      ? "Externo"
                      : r.starting
                        ? "A ligar"
                        : r.unverified
                          ? "Por confirmar"
                          : r.reconnecting
                            ? "A reconectar"
                            : labels[r.state]}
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
