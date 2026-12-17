import { useEffect, useState } from "react";
import { CloudDownload } from "lucide-react";

type Result = { ok: boolean; version?: string };
type Props = {
  request: (command: string, args?: Record<string, unknown>) => Promise<Result>;
  active: number;
  busy: boolean;
  onExit: () => void;
};

export function UpdateNotice({request, active, busy, onExit}: Props) {
  const [version, setVersion] = useState("");
  const [later, setLater] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let disposed = false;
    async function read() {
      try {
        const result = await request("updateStatus");
        if (!disposed && result.ok) setVersion(result.version || "");
      } catch {
        // Keep the current notice until the local session responds again.
      }
    }
    void read();
    const timer = setInterval(read, 60000);
    return () => { disposed = true; clearInterval(timer); };
  }, [request]);
  useEffect(() => {
    setConfirm(false);
    setFailed(false);
  }, [version]);

  if (!version || version === later) return null;
  async function restart() {
    setPending(true);
    try {
      const result = await request("restartUpdate", {version, confirm: true});
      if (result.ok) return onExit();
    } catch {
      // The session may already have restarted.
    }
    setFailed(true);
    setPending(false);
  }
  return (
    <section className="message update-notice" aria-label="Atualização disponível">
      <CloudDownload size={22} aria-hidden />
      <div role="status">
        <strong>TN-LX {version} disponível</strong>
        <div>{confirm
          ? (active ? (active === 1 ? "Há 1 túnel ativo. " : `Há ${active} túneis ativos. `) : "") +
            "A sessão vai reiniciar num novo separador. Guarda o trabalho antes de continuar."
          : "Atualização verificada. Podes continuar a trabalhar e instalá-la na próxima abertura."}</div>
        {failed && <div role="alert">Não foi possível confirmar o reinício. Volta a abrir pelo lançador.</div>}
      </div>
      <button disabled={pending} onClick={() => setLater(version)}>Mais tarde</button>
      <button className="metal" disabled={busy || pending}
        onClick={() => confirm ? void restart() : setConfirm(true)}>
        {pending ? "A reiniciar" : confirm ? "Confirmar reinício" : "Atualizar agora"}
      </button>
    </section>
  );
}
