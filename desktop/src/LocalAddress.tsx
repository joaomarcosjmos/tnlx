import { t } from "./i18n";
import React, { useState } from "react";
import { Copy, Globe, Network } from "lucide-react";
import { confirmedTunnel, describe, request, type Tunnel } from "./engine";

export type AddressFormat = { scheme: "" | "https" | "http"; path: string };
const formats = () => ([
  ["", t("Host and port")],
  ["https", "HTTPS"],
  ["http", "HTTP"],
] as const);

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
        setMessage(t("Sent to browser"));
      } else {
        await navigator.clipboard.writeText(value);
        setMessage(scheme ? t("URL copied") : t("Address copied"));
      }
      remember({ scheme, path: scheme ? path : "" });
    } catch (e) {
      if (open && e === "stale") setStale(true);
      else
        setError(
          open
            ? describe(e)
            : t("Copy failed. Select the address and copy it manually."),
        );
    } finally {
      setPending(false);
    }
  }
  if (stale)
    return (
      <p role="alert">
        {t("Connection changed. Reload the list before opening it again.")}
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
          {t("Tunnel inactive. You can copy the address now. Connect before using it.")}
        </p>
      )}
      <div
        role="group"
        aria-label={t("Address format")}
        className="endpoint-tabs"
      >
        {formats().map(([id, label]) => (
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
          {t("Path")}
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
          {t("For databases and other TCP services, use this address in your client. Choose HTTP or HTTPS for web services.")}
        </p>
      )}
      {valid ? (
        <code className="endpoint-preview">{value}</code>
      ) : (
        <p role="alert">
          {t("Enter a path such as /index.html without a domain, parameters or spaces.")}
        </p>
      )}
      <section className="endpoint-actions">
        <button className="metal" disabled={locked} onClick={() => act(false)}>
          <Copy size={15} />
          {scheme ? t("Copy URL") : t("Copy address")}
        </button>
        {scheme && connected && (
          <button
            className="action"
            disabled={locked}
            onClick={() => act(true)}
          >
            <Globe size={15} />
            {t("Open in browser")}
          </button>
        )}
      </section>
      {error && <p role="alert">{t(error)}</p>}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
