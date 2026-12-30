import { t, previewText } from "./i18n";
import { useEffect, useRef, useState } from "react";
import { Cloud, ShieldCheck } from "lucide-react";
import { describe, type Snapshot } from "./engine";

type Reply = {
  ok: boolean;
  error?: string;
  connected?: boolean;
  candidate?: boolean;
  offers?: Array<{
    label: string;
    token: string;
    version: number;
    fingerprint: string;
    changes: string[];
    existing: number;
    conflicts: string[];
  }>;
  fingerprint?: string;
  version?: number;
  token?: string;
  changes?: string[];
  conflicts?: string[];
  existing?: number;
  snapshot?: Snapshot & { ok?: boolean };
};
type Props = {
  settings?: boolean;
  revision: string;
  busy: boolean;
  request: (command: string, args: Record<string, unknown>) => Promise<Reply>;
  apply: (next: Snapshot) => void;
  exclusive: (fn: () => Promise<void>) => Promise<void>;
};
const warnings = (): Record<string, string> => ({
  sync_missing:
    t("Could not find catalogo.tnlx. Check the folder and OneDrive sync."),
  sync_signature:
    t("The signature or key changed. Verify the source with the catalog owner."),
  sync_version:
    t("Old or reused version. Check with the catalog owner."),
});

export function PrivateCatalog({
  settings,
  revision,
  busy,
  request,
  apply,
  exclusive,
}: Props) {
  const [view, setView] = useState<Reply>();
  const [error, setError] = useState("");
  const [later, setLater] = useState(
    () => sessionStorage.getItem("tnlx-catalog-later") ?? ""
  );
  const sequence = useRef(0);
  const working = useRef(false);
  const marker = JSON.stringify([
    revision,
    view?.version,
    error,
    view?.offers?.map((o) => [o.fingerprint, o.version]),
  ]);
  const defer = () => {
    sessionStorage.setItem("tnlx-catalog-later", marker);
    setLater(marker);
  };
  async function send(action: string, token = view?.token) {
    if (action === "status" && working.current) return;
    working.current = true;
    const id = ++sequence.current;
    try {
      const result = await request("privateCatalog", {
        action,
        revision,
        token,
        ...(action === "status" ? { discover: true } : {}),
      });
      if (sequence.current !== id) return;
      if (!result.ok) throw result.error;
      if (result.snapshot?.ok === false) throw "stale";
      setError("");
      setView(result);
      if (result.snapshot) apply(result.snapshot);
    } catch (e) {
      if (sequence.current !== id || e === "cancelled") return;
      if (action === "setup") setView({ok:true,connected:false});
      setError(warnings()[String(e)] || describe(e));
    } finally {
      if (sequence.current === id) working.current = false;
    }
  }
  useEffect(() => {
    setView(undefined);
    setError("");
    void send("status");
    const timer = settings
      ? undefined
      : setInterval(() => void send("status"), 60000);
    return () => {
      sequence.current++;
      working.current = false;
      clearInterval(timer);
    };
  }, [revision, settings, request]);
  const act = (action: string) => () => void exclusive(() => send(action));
  const count = view?.changes?.length || 0;
  const conflicts = view?.conflicts?.length || 0;
  if (view?.offers?.length && !error) {
    if (!settings && later === marker) return null;
    return (
      <section
        className="message private-discovery"
        aria-label={t("OneDrive catalogs")}
      >
        <div className="discovery-heading">
          <Cloud size={20} aria-hidden />
          <strong role="status">
            {view.offers.length === 1
              ? t("Private catalog found in OneDrive")
              : t("Choose a OneDrive catalog")}
          </strong>
          {!settings && (
            <button type="button" disabled={busy} onClick={defer}>
              {t("Later")}
            </button>
          )}
        </div>
        <p>
          {t("Verify the fingerprint with the owner through a separate channel before trusting this key. Only new tunnels will be added. Active connections stay open.")}
        </p>
        {view.offers.map((offer) => (
          <div className="discovery-option" key={offer.token}>
            <div>
              <strong>{offer.label}</strong> {t("· version")} {offer.version}
              <div>
                {offer.changes.length} {t("new ·")} {offer.existing} {t("duplicates ·")}{" "}
                {offer.conflicts.length} {t("conflicts")}
              </div>
              SHA-256 <code>{offer.fingerprint}</code>
              {(offer.changes.length > 0 || offer.conflicts.length > 0) && (
                <details>
                  <summary>{t("View changes")}</summary>
                  {offer.changes.length > 0 && (
                    <ul>
                      {offer.changes.map((row, i) => (
                        <li key={i}>{previewText(row)}</li>
                      ))}
                    </ul>
                  )}
                  {offer.conflicts.length > 0 && (
                    <>
                      <strong>{t("Skipped due to conflicts")}</strong>
                      <ul>
                        {offer.conflicts.map((row, i) => (
                          <li key={i}>{previewText(row)}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </details>
              )}
            </div>
            <button
              type="button"
              className="metal"
              disabled={busy}
              onClick={() => void exclusive(() => send("setup", offer.token))}
            >
              {offer.changes.length === 0
                ? t("Set up catalog")
                : offer.changes.length === 1
                ? t("Set up and add 1 tunnel")
                : t("Set up and add ") + offer.changes.length + t(" tunnels")}
            </button>
          </div>
        ))}
        {settings && (
          <button type="button" disabled={busy} onClick={act("pick")}>
            {t("Choose another folder")}
          </button>
        )}
      </section>
    );
  }
  if (!settings && ((!error && !count && !conflicts) || later === marker))
    return null;
  return (
    <section
      className="message update-notice private-sync"
      aria-label={t("Private catalog")}
    >
      {view?.candidate ? <ShieldCheck size={22} /> : <Cloud size={22} />}
      <div role="status">
        <strong>
          {t("Private catalog")}{view?.version ? t(" · version ") + view.version : ""}
        </strong>
        {error ? (
          <p>{t(error)} {t("Your local list is still available.")}</p>
        ) : view?.candidate ? (
          <>
            <p>
              {t("Compare this fingerprint with the one you received from the owner through a separate channel. Confirm only if they match.")}
            </p>
            <code>{view.fingerprint}</code>
          </>
        ) : view?.connected ? (
          <>
            {count || conflicts ? (
              <>
                <p>
                  {count} {t("new ·")} {view.existing} {t("duplicates ·")} {conflicts}{" "}
                  {t("conflicts. Only new tunnels will be added.")}
                </p>
                <details>
                  <summary>{t("View changes")}</summary>
                  <ul>
                    {view.changes?.map((row, i) => (
                      <li key={i}>{previewText(row)}</li>
                    ))}
                  </ul>
                  {conflicts > 0 && (
                    <>
                      <strong>{t("Skipped due to conflicts")}</strong>
                      <ul>
                        {view.conflicts?.map((row, i) => (
                          <li key={i}>{previewText(row)}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </details>
              </>
            ) : (
              <p>
                {t("Version verified. TN-LX checks the folder every minute while the tunnel list is open.")}
              </p>
            )}
            {settings && (
              <details>
                <summary>{t("Trusted key")}</summary>
                <code>{view.fingerprint}</code>
              </details>
            )}
          </>
        ) : (
          <p>
            {t("Choose the local folder containing catalogo.tnlx. If you only see it online, check OneDrive sync. The link applies to this profile and CSV.")}
          </p>
        )}
      </div>
      {settings &&
        (view?.connected || (error && !view?.candidate && !view)) && (
          <button type="button" disabled={busy} onClick={act("disconnect")}>
            {t("Disconnect sync")}
          </button>
        )}
      {settings && view && !view.connected && !view.candidate && (
        <button type="button" disabled={busy} onClick={act("status")}>
          {t("Search OneDrive")}
        </button>
      )}
      {settings && view && !view.connected && !view.candidate && (
        <button type="button" disabled={busy} onClick={act("pick")}>
          {t("Choose folder")}
        </button>
      )}
      {settings && view?.candidate && (
        <>
          <button type="button" disabled={busy} onClick={act("status")}>
            {t("Cancel connection")}
          </button>
          {!error && (
            <button
              type="button"
              className="metal"
              disabled={busy}
              onClick={act("connect")}
            >
              {t("Confirm key")}
            </button>
          )}
        </>
      )}
      {settings && view?.connected && (
        <button type="button" disabled={busy} onClick={act("check")}>
          {t("Check now")}
        </button>
      )}
      {!settings && error && (
        <button type="button" disabled={busy} onClick={act("status")}>{t("Retry")}</button>
      )}
      {!settings && (
        <button type="button" disabled={busy} onClick={defer}>
          {t("Later")}
        </button>
      )}
      {!error && count > 0 && view?.token && (
        <button
          type="button"
          className="metal"
          disabled={busy}
          onClick={act("apply")}
        >
          {count === 1 ? t("Add 1 tunnel") : t("Add ") + count + t(" tunnels")}
        </button>
      )}
    </section>
  );
}
