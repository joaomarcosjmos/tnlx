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
const warnings: Record<string, string> = {
  sync_missing:
    "Não encontrei catalogo.tnlx. Verifica a pasta e a sincronização do OneDrive.",
  sync_signature:
    "A assinatura ou a chave mudou. Confirma a origem com o responsável pelo catálogo.",
  sync_version:
    "Versão antiga ou reutilizada. Confirma a versão com o responsável pelo catálogo.",
};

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
      setError(warnings[String(e)] || describe(e));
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
        aria-label="Catálogos do OneDrive"
      >
        <div className="discovery-heading">
          <Cloud size={20} aria-hidden />
          <strong role="status">
            {view.offers.length === 1
              ? "Catálogo privado encontrado no OneDrive"
              : "Escolhe o catálogo do OneDrive"}
          </strong>
          {!settings && (
            <button type="button" disabled={busy} onClick={defer}>
              Mais tarde
            </button>
          )}
        </div>
        <p>
          Confirma a impressão digital com o responsável por outro canal antes
          de confiar na chave. Só os novos túneis serão adicionados. As ligações
          ficam como estão.
        </p>
        {view.offers.map((offer) => (
          <div className="discovery-option" key={offer.token}>
            <div>
              <strong>{offer.label}</strong> · versão {offer.version}
              <div>
                {offer.changes.length} novos · {offer.existing} repetidos ·{" "}
                {offer.conflicts.length} conflitos
              </div>
              SHA-256 <code>{offer.fingerprint}</code>
              {(offer.changes.length > 0 || offer.conflicts.length > 0) && (
                <details>
                  <summary>Ver alterações</summary>
                  {offer.changes.length > 0 && (
                    <ul>
                      {offer.changes.map((row, i) => (
                        <li key={i}>{row}</li>
                      ))}
                    </ul>
                  )}
                  {offer.conflicts.length > 0 && (
                    <>
                      <strong>Ignorados por conflito</strong>
                      <ul>
                        {offer.conflicts.map((row, i) => (
                          <li key={i}>{row}</li>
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
                ? "Configurar catálogo"
                : offer.changes.length === 1
                ? "Configurar e adicionar 1 túnel"
                : "Configurar e adicionar " + offer.changes.length + " túneis"}
            </button>
          </div>
        ))}
        {settings && (
          <button type="button" disabled={busy} onClick={act("pick")}>
            Escolher outra pasta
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
      aria-label="Catálogo privado"
    >
      {view?.candidate ? <ShieldCheck size={22} /> : <Cloud size={22} />}
      <div role="status">
        <strong>
          Catálogo privado{view?.version ? " · versão " + view.version : ""}
        </strong>
        {error ? (
          <p>{error} A lista local continua disponível.</p>
        ) : view?.candidate ? (
          <>
            <p>
              Compara esta impressão digital com a que recebeste do responsável
              por um canal separado. Só confirma se coincidirem.
            </p>
            <code>{view.fingerprint}</code>
          </>
        ) : view?.connected ? (
          <>
            {count || conflicts ? (
              <>
                <p>
                  {count} novos · {view.existing} repetidos · {conflicts}{" "}
                  conflitos. Só serão adicionados os novos.
                </p>
                <details>
                  <summary>Ver alterações</summary>
                  <ul>
                    {view.changes?.map((row, i) => (
                      <li key={i}>{row}</li>
                    ))}
                  </ul>
                  {conflicts > 0 && (
                    <>
                      <strong>Ignorados por conflito</strong>
                      <ul>
                        {view.conflicts?.map((row, i) => (
                          <li key={i}>{row}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </details>
              </>
            ) : (
              <p>
                Versão verificada. A pasta é consultada a cada minuto com a
                lista de túneis aberta.
              </p>
            )}
            {settings && (
              <details>
                <summary>Chave de confiança</summary>
                <code>{view.fingerprint}</code>
              </details>
            )}
          </>
        ) : (
          <p>
            Escolhe a pasta local que contém catalogo.tnlx. Se a pasta estiver
            apenas na web, confirma a sincronização do OneDrive. A ligação é
            guardada para este perfil e CSV.
          </p>
        )}
      </div>
      {settings &&
        (view?.connected || (error && !view?.candidate && !view)) && (
          <button type="button" disabled={busy} onClick={act("disconnect")}>
            Desligar sincronização
          </button>
        )}
      {settings && view && !view.connected && !view.candidate && (
        <button type="button" disabled={busy} onClick={act("status")}>
          Procurar no OneDrive
        </button>
      )}
      {settings && view && !view.connected && !view.candidate && (
        <button type="button" disabled={busy} onClick={act("pick")}>
          Escolher pasta
        </button>
      )}
      {settings && view?.candidate && (
        <>
          <button type="button" disabled={busy} onClick={act("status")}>
            Cancelar ligação
          </button>
          {!error && (
            <button
              type="button"
              className="metal"
              disabled={busy}
              onClick={act("connect")}
            >
              Confirmar chave
            </button>
          )}
        </>
      )}
      {settings && view?.connected && (
        <button type="button" disabled={busy} onClick={act("check")}>
          Verificar agora
        </button>
      )}
      {!settings && error && (
        <button type="button" disabled={busy} onClick={act("status")}>Tentar novamente</button>
      )}
      {!settings && (
        <button type="button" disabled={busy} onClick={defer}>
          Mais tarde
        </button>
      )}
      {!error && count > 0 && view?.token && (
        <button
          type="button"
          className="metal"
          disabled={busy}
          onClick={act("apply")}
        >
          {count === 1 ? "Adicionar 1 túnel" : "Adicionar " + count + " túneis"}
        </button>
      )}
    </section>
  );
}
