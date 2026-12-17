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
  const title = "Atualizar para a versão " + updates.version;
  return (
    <button
      className="brand-update"
      title={title}
      aria-label={title}
      disabled={busy || updates.pending}
      onClick={updates.open}
    >
      Update
    </button>
  );
}

const time = (seconds: number) =>
  new Date(seconds * 1000).toLocaleTimeString("pt-PT", {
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
        Verificação automática a cada 15 minutos e ao voltar à aplicação, se
        passaram pelo menos 5 minutos desde a última consulta.
      </p>
      {status?.lastCheck != null && (
        <p className="update-times">
          <span>Última verificação às {time(status.lastCheck)}</span>
          {status.nextCheck != null && (
            <span>Próxima verificação às {time(status.nextCheck)}</span>
          )}
        </p>
      )}
      <div role="status">
        {checking
          ? "A verificar a assinatura e a versão…"
          : status?.failed
          ? "Não foi possível verificar a versão mais recente. Tenta novamente."
          : !version && status?.lastCheck
          ? "A aplicação está atualizada."
          : null}
        {version && <p>Versão {version} verificada e pronta a instalar.</p>}
      </div>
      <div className="update-controls">
        <button
          type="button"
          className="action"
          disabled={busy || checking}
          onClick={updates.check}
        >
          Verificar versão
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
            Atualizar agora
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
        title={"Atualizar para TN-LX " + version}
        close={updates.close}
        action={pending ? "A reiniciar" : "Confirmar reinício"}
        onAction={updates.restart}
        disabled={busy || pending}
      >
        {!!active && (
          <p className="warning">
            {active === 1
              ? "Há 1 túnel ativo."
              : "Há " + active + " túneis ativos."}
          </p>
        )}
        <p>
          A sessão vai reiniciar num novo separador. Guarda o trabalho antes de
          continuar.
        </p>
        {updates.failed && (
          <p role="alert">
            Não foi possível confirmar o reinício. Volta a verificar a versão ou
            abre a aplicação pelo lançador.
          </p>
        )}
      </Dialog>
    );
  if (hidden || updates.deferred) return null;
  return (
    <section
      className="message update-notice"
      aria-label="Atualização disponível"
    >
      <CloudDownload size={22} aria-hidden />
      <div role="status">
        <strong>TN-LX {version} disponível</strong>
        <div>
          Atualização verificada. Podes instalá-la agora ou na próxima abertura.
        </div>
      </div>
      <button onClick={updates.defer}>Mais tarde</button>
      <button className="metal" disabled={busy} onClick={updates.open}>
        Atualizar agora
      </button>
    </section>
  );
}
