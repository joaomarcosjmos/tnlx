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
            Voltar à gestão
          </button>
        )}
        <button id="cancel" className="action" onClick={close}>
          {action ? "Cancelar" : "Fechar"}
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
      <Dialog title="Origem da configuração" close={close}>
        <p>
          As escolhas aplicam-se apenas a esta sessão. Escolher um CSV mantém o
          perfil SSH atual. A pasta de perfil usa app_config.json e o CSV
          configurado ou tuneis.csv.
        </p>
        <div className="sourceActions">
          <button
            className="action"
            disabled={busy}
            onClick={() => select("csv")}
          >
            Escolher CSV
          </button>
          <button
            className="action"
            disabled={busy}
            onClick={() => select("profile")}
          >
            Escolher perfil
          </button>
        </div>
      </Dialog>
    );
  if (panel.type === "activity")
    return (
      <Dialog
        title="Atividade da sessão"
        close={close}
        action={events.length ? "Limpar histórico" : undefined}
        onAction={clear}
      >
        {!events.length
          ? "Sem atividade nesta sessão."
          : events.map((e, i) => <div key={i}>{e}</div>)}
      </Dialog>
    );
  if (panel.type === "exit")
    return (
      <Dialog
        title="Sair do TN-LX Desktop?"
        close={close}
        action="Sair"
        onAction={exit}
        disabled={busy}
      >
        <p>
          {revision
            ? rows.filter((r) => r.state === "up").length +
              " ligações ativas na última leitura."
            : "Estado das ligações indisponível."}{" "}
          Fechar a janela mantém os túneis em execução.
        </p>
      </Dialog>
    );
  if (panel.type === "diagnostics") {
    const names = {
      binary: "Cliente OpenSSH",
      host: "Servidor SSH configurado",
      identity: "Ficheiro de identidade",
      ports: "Portas distintas",
      csv: "Linhas do catálogo",
    };
    return (
      <Dialog title="Diagnóstico local" close={close}>
        <p>
          Estas verificações não iniciam sessões SSH. Use o detalhe de um
          serviço para testar a porta TCP.
        </p>
        {(Object.keys(names) as (keyof Checks)[]).map((k) => (
          <div className="row" key={k}>
            {names[k]}
            <span className={!panel.checks[k] ? "warning" : ""}>
              {panel.checks[k] ? "OK" : "Verificar"}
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
      <Dialog title="Endereço local" close={close}>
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
            A ligação mudou. Fecha esta janela e verifica o estado do túnel.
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
          ["up", "down"].includes(status) ? "Testar porta TCP" : undefined
        }
        disabled={busy || !revision}
        onAction={() => run("check", revision, [r])}
      >
        <p>
          {current?.external
            ? "Externo"
            : current?.starting
              ? "A ligar"
              : current?.unverified
                ? "Por confirmar"
                : labels[status]}{" "}
          ({r.origin === "local" ? "sobreposição local" : "CSV partilhado"})
        </p>
        <dl className="endpoints">
          <dt>Endereço local</dt>
          <dd>127.0.0.1:{r.local_port}</dd>
          <dt>Destino remoto</dt>
          <dd>
            {r.remote_ip}:{r.remote_port}
          </dd>
        </dl>
        <p>
          {current?.external
            ? `Já existe um encaminhamento SSH para este destino na porta ${r.local_port}. Podes testar a ligação aqui. Para a fechar, usa a aplicação que a iniciou.`
            : current?.starting
              ? "A aguardar a abertura da porta local."
              : current?.unverified
                ? "Não foi possível confirmar a escuta local."
                : status === "up"
                  ? "Encaminhamento SSH detetado. A acessibilidade da porta é verificada separadamente."
                  : status === "down"
                    ? "Sem encaminhamento SSH detetado."
                    : status === "conflict"
                      ? current?.port_issue === "duplicate"
                        ? `A porta ${r.local_port} também está configurada em ${current.port_peer}. Escolhe outra porta para este serviço.`
                        : current?.port_issue === "ssh"
                          ? `A porta ${r.local_port} já está associada a outro encaminhamento SSH.`
                          : `A porta ${r.local_port} já está em uso ou reservada pelo sistema.`
                      : describe(status)}
        </p>
        {current && status === "conflict" && (
          <>
            <p>
              A alteração só se aplica neste computador e mantém as ligações
              existentes.
            </p>
            <button
              className="action"
              disabled={busy || !revision}
              onClick={() => edit(current, true)}
            >
              {current.suggested_port
                ? "Usar porta " + current.suggested_port
                : "Escolher outra porta"}
            </button>
          </>
        )}
        {current && (
          <button
            className="action"
            disabled={busy || !revision}
            aria-label={"Editar " + r.service + " " + r.group}
            onClick={() => edit(current)}
          >
            Editar túnel
          </button>
        )}
      </Dialog>
    );
  }
  if (panel.type === "confirm") {
    const { op, targets, hidden } = panel;
    const text =
      (op === "up" ? "Ligar " : op === "restart" ? "Reiniciar " : "Desligar ") +
      targets.length +
      (targets.length === 1 ? " túnel" : " túneis");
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
          <p role="alert">A seleção mudou. Cancele e confirme novamente.</p>
        )}
        {targets.some((t) =>
          /(^|[^a-z])(prd|prod|production|produção)([^a-z]|$)/i.test(t.group),
        ) && (
          <p className="warning">
            Inclui serviços de produção. Confirma o ambiente e os destinos.
          </p>
        )}
        {op === "restart" && (
          <p className="warning">
            Recarregar a configuração e interromper temporariamente estas
            ligações. A nova ligação pode falhar.
          </p>
        )}
        {op !== "up" && (
          <p>Esta ação também pode desligar túneis iniciados pela CLI.</p>
        )}
        {hidden > 0 && (
          <p className="warning">
            {hidden} serviço(s) oculto(s) pelos filtros.
          </p>
        )}
        {targets.map((r, i) => (
          <div key={i}>
            <b>
              {r.group} / {r.service}
            </b>
            <br />
            Porta local {r.local_port}, destino {r.remote_ip}:{r.remote_port}
            {r.reconnecting ? ". Cancelar reconexão" : ""}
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
        title={panel.op === "check" ? "Teste TCP" : "Resultado por serviço"}
        close={close}
        action={
          failed.length && panel.revision === revision
            ? "Repetir falhas"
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
