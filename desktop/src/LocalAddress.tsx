import React, { useState } from "react";
import { Copy, Globe, Network } from "lucide-react";
import { confirmedTunnel, describe, request, type Tunnel } from "./engine";

export type AddressFormat = { scheme: "" | "https" | "http"; path: string };
const formats = [
  ["", "Host e porta"],
  ["https", "HTTPS"],
  ["http", "HTTP"],
] as const;

export function LocalAddress({
  row,
  revision,
  initial,
  remember,
  busy,
}: {
  row: Tunnel;
  revision: string;
  initial?: AddressFormat;
  remember: (value: AddressFormat) => void;
  busy: boolean;
}) {
  const [{ scheme, path }, setFormat] = useState<AddressFormat>(
    initial ?? { scheme: "", path: "" },
  );
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);
  const route = path || "/";
  const valid =
    !scheme ||
    (/^\/[A-Za-z0-9._~/-]{0,255}$/.test(route) &&
      !route.includes("//") &&
      !route.split("/").some((part) => part === "." || part === ".."));
  const host = "127.0.0.1:" + Number(row.local_port);
  const value = scheme ? scheme + "://" + host + route : host;
  const connected = confirmedTunnel(row);
  const locked = busy || pending || !valid || stale;
  function update(format: AddressFormat) {
    setFormat(format);
    setMessage("");
    setError("");
  }
  async function act(open: boolean) {
    if (locked || (open && (!scheme || !connected))) return;
    setPending(true);
    setMessage("");
    setError("");
    try {
      if (open) {
        await request("open_tunnel", {
          revision,
          target: { group: row.group, service: row.service },
          instance: row.instance,
          scheme,
          path: route,
        });
        setMessage("Pedido enviado ao navegador");
      } else {
        await navigator.clipboard.writeText(value);
        setMessage(scheme ? "URL copiada" : "Endereço copiado");
      }
      remember({ scheme, path: scheme ? path : "" });
    } catch (e) {
      if (open && e === "stale") setStale(true);
      else
        setError(
          open
            ? describe(e)
            : "Não foi possível copiar. Seleciona o endereço e copia-o manualmente.",
        );
    } finally {
      setPending(false);
    }
  }
  if (stale)
    return (
      <p role="alert">
        A ligação mudou. Recarrega a lista antes de voltar a abrir.
      </p>
    );
  return (
    <section className="local-endpoint">
      <p>
        <b>
          {row.group} / {row.service}
        </b>
      </p>
      {!connected && (
        <p>
          Túnel inativo. Podes copiar o endereço agora. Liga o túnel antes de o
          usar.
        </p>
      )}
      <div
        role="group"
        aria-label="Formato do endereço"
        className="endpoint-tabs"
      >
        {formats.map(([id, label]) => (
          <button
            key={id}
            disabled={pending}
            aria-pressed={scheme === id}
            onClick={() => update({ scheme: id, path })}
          >
            {id ? null : <Network size={15} />}
            {label}
          </button>
        ))}
      </div>
      {scheme ? (
        <label>
          Caminho
          <input
            type="text"
            disabled={pending}
            maxLength={256}
            placeholder="/index.html"
            value={path}
            spellCheck={false}
            autoComplete="off"
            aria-invalid={!valid}
            onChange={(event) => update({ scheme, path: event.target.value })}
          />
        </label>
      ) : (
        <p>
          Para bases de dados e outros serviços TCP, usa este endereço no teu
          cliente. Escolhe HTTP ou HTTPS apenas se o serviço tiver uma página
          web.
        </p>
      )}
      {valid ? (
        <code className="endpoint-preview">{value}</code>
      ) : (
        <p role="alert">
          Indica apenas o caminho, por exemplo /index.html. Não incluas um
          domínio, parâmetros ou espaços.
        </p>
      )}
      <section className="endpoint-actions">
        <button className="metal" disabled={locked} onClick={() => act(false)}>
          <Copy size={15} />
          {scheme ? "Copiar URL" : "Copiar endereço"}
        </button>
        {scheme && connected && (
          <button
            className="action"
            disabled={locked}
            onClick={() => act(true)}
          >
            <Globe size={15} />
            Abrir no navegador
          </button>
        )}
      </section>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
