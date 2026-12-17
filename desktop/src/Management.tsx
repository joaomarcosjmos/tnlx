import React, { useState, useEffect, useRef } from "react";
import { version as appVersion } from "../package.json";
import { PrivateCatalog } from "./PrivateCatalog";
import { UpdateSettings, type Updates } from "./UpdateNotice";
import { localRequest } from "./local";
import { InlineGuide, example } from "./Help";
import { Dialog } from "./TunnelActions";
import { describe, request, type Snapshot, type Tunnel } from "./engine";
import {
  Plus,
  FilePenLine,
  Power,
  FileJson,
  Cloud,
  KeyRound,
  Archive,
  FileCheck2,
  MapPinned,
  FileText,
  FolderOpen,
  FileClock,
  FilePlus2,
} from "lucide-react";

const menu = [
  ["add", "Novo túnel", Plus],
  ["document", "Editar CSV", FilePenLine],
  ["import", "Importar JSON", FileJson],
  ["pull", "Sincronizar CSV", Cloud],
  ["restore", "Restaurar cópia", Archive],
  ["settings", "Configuração SSH", KeyRound],
  ["export", "Exportar mapa de portas", MapPinned],
  ["apex", "Validar JSON APEX", FileCheck2],
  ["report", "Gerar relatório HTML", FileText],
] as const;
type Mode = (typeof menu)[number][0] | "menu" | "edit" | "initialize";
export type Task = {
  mode: Mode;
  row?: Tunnel;
  portFix?: boolean;
  group?: string;
};
type Preview = {
  file: string;
  token: string | null;
  changes: string[];
  conflicts?: string[];
  existing?: number;
  preserved?: number;
};

function readUpdate(file: File): Promise<string> {
  if (!file.size || file.size > 512 * 1024)
    return Promise.reject("catalog_size");
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = reader.onabort = () => reject("catalog_file");
    reader.readAsDataURL(file);
  });
}
const agentAdvice = {
  ready:
    "O agente tem chaves carregadas. Ativa esta opção se já o usas no terminal.",
  empty:
    "O agente está ativo, mas sem chaves. Desbloqueia a chave no teu gestor SSH.",
  offline:
    "O agente predefinido está indisponível. Confirma se está em execução.",
  missing: "Não encontrei o ssh-add para verificar o agente.",
  unknown: "Não foi possível verificar o agente predefinido.",
};
type Hosts = {
  ssh_host: string;
  jump_hosts: Record<string, string>;
  aliases?: string[];
  agent_status?: keyof typeof agentAdvice;
  ssh_agent?: boolean;
};
const fields = {
  group: "Grupo",
  service: "Serviço",
  local_port: "Porta local",
  remote_ip: "Destino ou IP",
  remote_port: "Porta remota",
};
type Props = {
  updates: Updates;
  task: Task;
  catalog?: Snapshot;
  busy: boolean;
  close: () => void;
  apply: (v: Snapshot) => void;
  select: () => void;
  reload: () => void;
  restart: () => void;
  exclusive: (fn: () => Promise<void>) => Promise<void>;
};
export function Management({
  updates,
  task,
  catalog,
  busy,
  close,
  apply,
  select,
  reload,
  restart,
  exclusive,
}: Props) {
  const [mode, setMode] = useState(task.mode);
  const [preview, setPreview] = useState<Preview>();
  const picker = useRef<HTMLInputElement>(null);
  const [updateName, setUpdateName] = useState("");
  const [error, setError] = useState("");
  const [release, setRelease] = useState<string | null>();
  const newer =
    release && release.localeCompare(appVersion, "en", { numeric: true }) > 0;
  const [output, setOutput] = useState("");
  const [hosts, setHosts] = useState<Hosts>();
  const [original] = useState(catalog);
  const revision = original?.revision ?? "";
  const prefs = original?.settings;
  const [text, setText] = useState("");
  const [documents, setDocuments] = useState<
    Partial<Record<Tunnel["origin"], string>>
  >({});
  const portFix = task.portFix && mode === "edit";
  const [scope, setScope] = useState(
    portFix
      ? "local"
      : (task.row?.origin ?? (mode === "add" ? "local" : "shared")),
  );
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.keys(fields).map((k) => [
        k,
        portFix && k === "local_port"
          ? (task.row?.suggested_port ?? "")
          : (task.row?.[k as keyof typeof fields] ??
            (k === "group" ? (task.group ?? "") : "")),
      ]),
    ),
  );
  const [changes, setChanges] = useState<Record<string, unknown>>({});
  const patch = (key: string, value: unknown) =>
    setChanges((old) => ({ ...old, [key]: value }));
  const changed = revision !== (catalog?.revision ?? "");
  function perform(fn: () => Promise<void>) {
    setError("");
    void exclusive(async () => {
      try {
        await fn();
      } catch (e) {
        if (preview?.conflicts) {
          setPreview(undefined);
          setUpdateName("");
          setError(
            e === "conflict"
              ? "Uma porta ficou ocupada. Seleciona o ficheiro novamente para rever os conflitos."
              : describe(e),
          );
          return;
        }
        if (portFix && e === "conflict") {
          setPreview(undefined);
          setError(
            "Essa porta já não está disponível. Escolhe outra porta local.",
          );
          return;
        }
        if (e !== "cancelled") setError(describe(e));
      }
    });
  }
  useEffect(() => {
    if (mode !== "settings") return;
    let disposed = false;
    request<Hosts>("tools", { kind: "preferences", revision }).then(
      (value) => {
        if (!disposed) setHosts(value);
      },
      (e) => {
        if (!disposed) setError(describe(e));
      },
    );
    return () => {
      disposed = true;
    };
  }, [mode, revision]);
  useEffect(() => {
    if (mode !== "document" || documents[scope] !== undefined) return;
    let disposed = false;
    request<{ text: string }>("tools", {
      kind: "document",
      revision,
      scope,
    }).then(
      (data) => {
        if (!disposed) setDocuments((old) => ({ ...old, [scope]: data.text }));
      },
      (e) => {
        if (!disposed) setError(describe(e));
      },
    );
    return () => {
      disposed = true;
    };
  }, [mode, scope, revision, documents]);
  function open(next: Mode) {
    setError("");
    if (next === "apex" || next === "export" || next === "report") {
      perform(async () => {
        const saved = await request<{ text?: string }>("tools", {
          kind: next,
          revision,
        });
        setOutput(saved.text ?? "Ficheiro guardado.");
      });
    } else {
      setScope(next === "add" ? "local" : "shared");
      setMode(next);
    }
  }
  const [extraGroup, setExtraGroup] = useState("");
  const defaultHost = String(changes.ssh_host ?? hosts?.ssh_host ?? "").trim();
  const suggestedHost = /^ssh\s+((?:[\w.-]+@)?[\w][\w.-]*)$/.exec(
    defaultHost,
  )?.[1];
  const jumps =
    (changes.jump_hosts as Record<string, string> | undefined) ??
    hosts?.jump_hosts ??
    {};
  const groupNames = [
    ...new Set([
      ...(original?.rows.map((r) => r.group) ?? []),
      ...Object.keys(jumps),
    ]),
  ].filter(Boolean);
  const hostError =
    mode === "settings" &&
    [defaultHost, ...Object.values(jumps)].some((v) => /^-|\s/.test(v.trim()));
  const activeCount =
    catalog?.rows.filter((r) => r.state === "up" && !r.external).length ?? 0;
  const descriptions = {
    add: "Configura uma ligação",
    settings: "Servidor, chave e grupos",
    document: "Altera várias linhas",
    import: "Substitui o CSV escolhido",
    pull: "Compara com a versão remota",
    restore: "Recupera a cópia anterior",
    export: "Guarda em Markdown",
    apex: "Verifica ficheiros JSON",
    report: "Guarda o resultado da análise",
  };
  function tool(key: keyof typeof descriptions) {
    const [, name, Icon] = menu.find((item) => item[0] === key)!;
    return (
      <button key={key} disabled={busy || changed} onClick={() => open(key)}>
        <Icon />
        <span>
          {name}
          <small>{descriptions[key]}</small>
        </span>
      </button>
    );
  }
  function backToMenu() {
    setMode("menu");
    setError("");
    setText("");
    setChanges({});
    setDocuments({});
    setHosts(undefined);
    setExtraGroup("");
    setOutput("");
  }

  function stage(kind: Mode | "remove") {
    perform(async () => {
      let payload: Record<string, unknown> = { scope };
      if (kind === "settings") {
        payload = { ...changes };
        if ("ssh_host" in payload) payload.ssh_host = defaultHost;
        if ("jump_hosts" in payload)
          payload.jump_hosts = Object.fromEntries(
            Object.entries(jumps)
              .map(([k, v]) => [k, v.trim()])
              .filter(([, v]) => v),
          );
        if (!payload.remove_identity) delete payload.remove_identity;
      } else if (kind === "import") payload.text = text;
      else if (kind === "document") payload.text = documents[scope];
      else if (kind === "pull") payload.url = text.trim();
      else if (kind === "edit" || kind === "add" || kind === "remove") {
        if (task.row)
          payload.target = { group: task.row.group, service: task.row.service };
        if (portFix && kind === "edit") payload.alternative = values.local_port;
        else if (kind !== "remove") payload.row = values;
      }
      setPreview(
        await request<Preview>("prepare", { revision, kind, payload }),
      );
    });
  }
  function reviewUpdate(file: File) {
    perform(async () => {
      const content = await readUpdate(file);
      const proposal = await request<Preview>("prepare", {
        revision,
        kind: "merge",
        payload: { content },
      });
      setUpdateName(file.name);
      setPreview(proposal);
    });
  }
  function submit() {
    if (preview && !preview.token) return;
    if (!preview && mode !== "initialize") {
      stage(mode);
      return;
    }
    perform(async () => {
      const next = preview
        ? await request<Snapshot>("commit", { token: preview.token })
        : await request<Snapshot>("tools", { kind: "initialize", revision });
      apply(next);
    });
  }
  const title = preview?.conflicts
    ? "Atualizar catálogo"
    : preview
      ? "Rever alterações"
      : mode === "edit"
        ? portFix
          ? "Alterar porta local"
          : "Editar túnel"
        : mode === "initialize"
          ? "Criar configuração"
          : (menu.find((item) => item[0] === mode)?.[1] ?? "Gestão");
  const check = (key: string, label: string, initial = false) => (
    <label className="check">
      <input
        type="checkbox"
        checked={Boolean(changes[key] ?? initial)}
        onChange={(e) => patch(key, e.target.checked)}
      />
      {label}
    </label>
  );
  return (
    <Dialog
      title={title}
      back={
        task.mode === "menu" && mode !== "menu" && !preview && !busy
          ? backToMenu
          : undefined
      }
      close={() => {
        if (!busy) close();
      }}
      action={
        preview?.conflicts
          ? preview.token
            ? "Aplicar atualização"
            : undefined
          : mode === "menu"
            ? undefined
            : preview
              ? "Confirmar alterações"
              : mode === "initialize"
                ? "Criar CSV"
                : mode === "pull"
                  ? "Obter e rever"
                  : "Rever alterações"
      }
      onAction={submit}
      disabled={
        busy ||
        changed ||
        !!(
          portFix &&
          (!Number.isInteger(Number(values.local_port)) ||
            Number(values.local_port) < 1024 ||
            Number(values.local_port) > 65535 ||
            Number(values.local_port) === Number(task.row?.local_port))
        ) ||
        (mode === "settings" && (!hosts || hostError)) ||
        (mode === "document" && documents[scope] === undefined)
      }
    >
      <section className="management">
        {changed && <p role="alert">{describe("stale")}</p>}
        {error && <p role="alert">{error}</p>}
        {busy && <p role="status">A processar</p>}
        {preview ? (
          <>
            {preview.conflicts ? (
              <>
                <p className="catalog-file">{updateName}</p>
                <div className="catalog-counts">
                  <span>
                    <b>{preview.changes.length}</b>Novos
                  </span>
                  <span>
                    <b>{preview.existing}</b>Repetidos
                  </span>
                  <span>
                    <b>{preview.conflicts.length}</b>Conflitos
                  </span>
                </div>
                <p className="advice">
                  {preview.preserved === 1
                    ? "1 túnel atual preservado."
                    : preview.preserved + " túneis atuais preservados."}{" "}
                  {preview.changes.length
                    ? "Só os novos serão adicionados a " + preview.file + "."
                    : "Nenhum túnel novo para adicionar."}
                </p>
                {preview.conflicts.length > 0 && (
                  <details className="advanced" open>
                    <summary>Conflitos ignorados</summary>
                    <ul>
                      {preview.conflicts.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </details>
                )}
                {preview.changes.length > 0 && <h3>Túneis a adicionar</h3>}
              </>
            ) : (
              <p>
                <strong>{preview.file}</strong>. A versão anterior do ficheiro
                fica guardada em .bak, se existir.
              </p>
            )}
            <ul>
              {preview.changes.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
            <button
              className="action"
              disabled={busy}
              onClick={() => {
                setPreview(undefined);
                setError("");
              }}
            >
              Voltar
            </button>
          </>
        ) : (
          <>
            {(mode === "add" ||
              mode === "settings" ||
              mode === "import" ||
              mode === "document") && (
              <InlineGuide
                key={mode}
                topic={mode === "document" ? "csv" : mode}
              />
            )}
            {mode === "initialize" && (
              <p>
                Criar um ficheiro tuneis.csv vazio na pasta de utilizador do
                TN-LX. Os ficheiros existentes serão preservados.
              </p>
            )}
            {mode === "menu" && (
              <>
                <section className="menu-head">
                  <span>{original?.source}</span>
                  <small>
                    {original?.overlay
                      ? "Com sobreposição local"
                      : "CSV partilhado"}
                  </small>
                </section>
                <h3>Túneis e acesso</h3>
                <section className="tools">
                  {tool("add")}
                  {tool("settings")}
                </section>
                <h3>Ficheiros</h3>
                <section className="tools">
                  <button disabled={busy} onClick={select}>
                    <FolderOpen />
                    <span>
                      Abrir CSV<small>Muda a lista desta sessão</small>
                    </span>
                  </button>
                  {tool("document")}
                  {tool("import")}
                  {tool("pull")}
                </section>
                {localRequest && revision && (
                  <PrivateCatalog settings revision={revision} busy={busy || changed}
                    request={localRequest} apply={apply} exclusive={exclusive} />
                )}
                <h3>Atualização</h3>
                <input
                  ref={picker}
                  type="file"
                  hidden
                  aria-label="Ficheiro de atualização"
                  accept=".csv,.txt,.zip"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (file) reviewUpdate(file);
                  }}
                />
                <section className="tools">
                  <button
                    disabled={busy || changed}
                    onClick={() => picker.current?.click()}
                  >
                    <FilePlus2 />
                    <span>
                      Atualizar catálogo
                      <small>Adicionar novos túneis de CSV, TXT ou ZIP</small>
                    </span>
                  </button>
                  <button disabled={busy} onClick={reload}>
                    <FileClock />
                    <span>
                      Recarregar CSV<small>Mantém as ligações abertas</small>
                    </span>
                  </button>
                  {activeCount > 0 && (
                    <button disabled={busy || changed} onClick={restart}>
                      <Power />
                      <span>
                        Recarregar e reiniciar
                        <small className="warning">
                          Interrompe{" "}
                          {activeCount === 1
                            ? "1 ligação"
                            : activeCount + " ligações"}{" "}
                          após confirmação
                        </small>
                      </span>
                    </button>
                  )}
                </section>
                <details className="advanced">
                  <summary>Aplicação TN-LX {appVersion}</summary>
                  {localRequest && updates.status?.enabled !== false ? (
                    <UpdateSettings updates={updates} busy={busy} close={close} />
                  ) : (<>
                  <p className="advice">
                    {localRequest
                      ? "A atualização automática está desativada nesta sessão."
                      : "A consulta ao GitHub é manual."}{" "}
                    O catálogo e as configurações ficam no computador.
                  </p>
                  <button
                    className="action"
                    disabled={busy}
                    onClick={() =>
                      perform(async () => {
                        setRelease(undefined);
                        const response = await request<{
                          version: string | null;
                        }>("tools", { kind: "version", revision });
                        setRelease(response.version);
                      })
                    }
                  >
                    Verificar versão
                  </button>
                  {release !== undefined && (
                    <p role="status">
                      {release === null
                        ? "Ainda não há uma versão pública disponível."
                        : newer
                          ? "Versão " + release + " disponível."
                          : "Já tens a versão mais recente ou uma versão posterior."}
                    </p>
                  )}
                  {newer && (
                    <>
                      <p className="advice">
                        {localRequest
                          ? "Fecha a sessão e volta a abrir pelo lançador. Se a atualização não estiver disponível, instala o novo pacote com o mesmo perfil."
                          : "Fecha o TN-LX e executa o instalador da nova versão para o teu sistema."}{" "}
                        Mantém uma cópia da versão anterior.
                      </p>
                      <button
                        disabled={busy}
                        className="action"
                        onClick={() =>
                          perform(async () => {
                            await request("tools", {
                              kind: "releases",
                              revision,
                            });
                          })
                        }
                      >
                        Abrir versões no GitHub
                      </button>
                    </>
                  )}
                  </>)}
                </details>
                <details className="advanced">
                  <summary>Restauro, exportação e validação</summary>
                  <section className="tools">
                    {tool("restore")}
                    {tool("export")}
                    {tool("apex")}
                    {tool("report")}
                  </section>
                  {output && <pre>{output}</pre>}
                </details>
              </>
            )}
            {["add", "import", "restore", "document"].includes(mode) && (
              <label>
                Ficheiro de destino
                <select
                  value={scope}
                  onChange={(e) => setScope(e.target.value as Tunnel["origin"])}
                >
                  <option value="local">Local (sobreposição pessoal)</option>
                  <option value="shared">
                    Partilhado ({original?.source})
                  </option>
                </select>
              </label>
            )}
            {mode === "document" && (
              <>
                <p>
                  Guarde um ficheiro de cada vez. A versão local tem prioridade
                  sobre a partilhada.
                </p>
                <label>
                  Conteúdo CSV
                  <textarea
                    spellCheck={false}
                    rows={13}
                    disabled={documents[scope] === undefined}
                    value={documents[scope] ?? ""}
                    onChange={(e) =>
                      setDocuments({ ...documents, [scope]: e.target.value })
                    }
                  />
                </label>
              </>
            )}
            {mode === "edit" && (
              <p>
                {scope === "local" ? "Sobreposição local" : "CSV partilhado"} /{" "}
                {task.row?.group} / {task.row?.service}
              </p>
            )}
            {(mode === "edit" || mode === "add") && (
              <>
                {portFix && (
                  <p>
                    Escolhe uma porta livre entre 1024 e 65535 para substituir a
                    porta {task.row?.local_port}. O CSV partilhado fica intacto.
                  </p>
                )}
                <section className="form-grid">
                  {Object.entries(fields)
                    .filter(([field]) => !portFix || field === "local_port")
                    .map(([field, label]) => (
                      <label key={field}>
                        {label}
                        <input
                          type={field.endsWith("port") ? "number" : "text"}
                          value={values[field]}
                          list={
                            field === "group" ? "existing-groups" : undefined
                          }
                          placeholder={
                            {
                              group: "LAB",
                              service: "PostgreSQL",
                              local_port: "15432",
                              remote_ip: "db.exemplo.pt",
                              remote_port: "5432",
                            }[field]
                          }
                          onChange={(e) =>
                            setValues({ ...values, [field]: e.target.value })
                          }
                        />
                      </label>
                    ))}
                </section>
                <datalist id="existing-groups">
                  {groupNames.map((name) => (
                    <option key={name} value={name} />
                  ))}
                </datalist>
                <p className="advice">
                  No teu computador, usa{" "}
                  <code>localhost:{values.local_port || "porta"}</code> para
                  chegar a{" "}
                  <code>
                    {values.remote_ip || "destino"}:
                    {values.remote_port || "porta"}
                  </code>{" "}
                  pelo servidor SSH.
                </p>
                {task.row?.state === "up" && (
                  <p className="warning">
                    Desliga este túnel antes de guardar ou remover.
                  </p>
                )}
                {mode === "edit" && !portFix && (
                  <button
                    className="action warning"
                    disabled={busy || changed}
                    onClick={() => stage("remove")}
                  >
                    Remover
                  </button>
                )}
              </>
            )}
            {mode === "pull" && (
              <>
                <p>
                  Obter um CSV e comparar com {original?.source}. Os túneis
                  locais mantêm prioridade.
                </p>
                <label>
                  URL do CSV
                  <input
                    type="url"
                    autoComplete="off"
                    placeholder={
                      prefs?.has_url
                        ? "Usar origem guardada"
                        : "https://exemplo.pt/tuneis.csv"
                    }
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                  />
                </label>
              </>
            )}
            {mode === "restore" && (
              <p>
                Recuperar a última cópia .bak do CSV escolhido. Pode rever as
                diferenças antes de guardar.
              </p>
            )}
            {mode === "import" && (
              <>
                <p>
                  O JSON substitui o conteúdo do ficheiro escolhido. Use campos
                  em português ou inglês.
                </p>
                <label>
                  Abrir ficheiro JSON
                  <input
                    type="file"
                    accept=".json"
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      if (!file) return;
                      try {
                        if (file.size > 1024 * 1024) throw "limit";
                        setText(await file.text());
                      } catch (err) {
                        setError(describe(err));
                      }
                    }}
                  />
                </label>
                <label>
                  Colar JSON
                  <textarea
                    rows={7}
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                  />
                </label>
                <button className="action" onClick={() => setText(example)}>
                  Inserir exemplo
                </button>
              </>
            )}
            {mode === "settings" && hosts && (
              <>
                <label>
                  Servidor SSH
                  <input
                    aria-describedby="host-advice"
                    autoComplete="off"
                    placeholder="utilizador@bastiao.exemplo.pt"
                    value={String(changes.ssh_host ?? hosts.ssh_host)}
                    onChange={(e) => patch("ssh_host", e.target.value)}
                  />
                </label>
                <p id="host-advice" className="advice">
                  Usa o mesmo destino que escreves depois de <code>ssh</code>.
                  Pode ser um alias do OpenSSH ou{" "}
                  <code>utilizador@servidor</code>.
                </p>
                {hosts.aliases?.length ? (
                  <section className="suggestions" aria-label="Perfis OpenSSH">
                    <span>Perfis OpenSSH</span>
                    {hosts.aliases.length <= 3 ? (
                      hosts.aliases.map((alias) => (
                        <button
                          key={alias}
                          className="action"
                          type="button"
                          onClick={() => patch("ssh_host", alias)}
                        >
                          Usar {alias}
                        </button>
                      ))
                    ) : (
                      <select
                        aria-label="Escolher perfil OpenSSH"
                        value=""
                        onChange={(e) => patch("ssh_host", e.target.value)}
                      >
                        <option disabled value="">
                          Escolher perfil
                        </option>
                        {hosts.aliases.map((alias) => (
                          <option key={alias}>{alias}</option>
                        ))}
                      </select>
                    )}
                  </section>
                ) : (
                  <section
                    className="suggestions"
                    aria-label="Exemplos de servidor"
                  >
                    <span>Exemplos</span>
                    <code>salto-lab</code>
                    <code>ana@bastiao.exemplo.pt</code>
                  </section>
                )}
                {hostError && (
                  <p role="alert">
                    Indica apenas o destino, sem o comando ssh, espaços ou
                    opções.
                  </p>
                )}
                {suggestedHost && (
                  <button
                    className="action"
                    onClick={() => patch("ssh_host", suggestedHost)}
                  >
                    Usar {suggestedHost}
                  </button>
                )}
                {check("ssh_agent", "Usar agente SSH", hosts.ssh_agent)}
                <p className="advice">
                  {agentAdvice[hosts.agent_status ?? "unknown"]} A opção
                  aplica-se a todos os grupos deste perfil.
                </p>
                <label>
                  Chave SSH
                  <select
                    value={
                      changes.choose_identity
                        ? "choose"
                        : changes.remove_identity
                          ? "remove"
                          : "keep"
                    }
                    onChange={(e) => {
                      patch("choose_identity", e.target.value === "choose");
                      patch("remove_identity", e.target.value === "remove");
                    }}
                  >
                    <option value="keep">
                      {prefs?.has_identity
                        ? "Manter chave configurada"
                        : "Usar configuração OpenSSH"}
                    </option>
                    <option value="choose">Escolher ficheiro ao rever</option>
                    {prefs?.has_identity && (
                      <option value="remove">Remover referência à chave</option>
                    )}
                  </select>
                </label>
                <p className="advice">
                  {changes.remove_identity
                    ? "O ficheiro da chave será preservado."
                    : changes.choose_identity
                      ? "Ao rever, escolhe a chave privada, por exemplo id_ed25519. O ficheiro .pub contém a chave pública."
                      : "Se usas uma chave protegida, desbloqueia-a no agente antes de ligar. Selecionar um ficheiro limita as identidades que o agente pode oferecer."}
                </p>
                <details className="advanced">
                  <summary>Servidores por grupo</summary>
                  <p className="advice">
                    Preenche apenas os grupos que usam outro bastião. Deixa o
                    campo vazio para usar o servidor principal.
                  </p>
                  {groupNames.map((name) => (
                    <label key={name}>
                      {name}
                      <small>
                        {Object.hasOwn(jumps, name) && jumps[name].trim()
                          ? "Servidor próprio"
                          : "Herdado (" +
                            (defaultHost || "Por configurar") +
                            ")"}
                      </small>
                      <input
                        aria-label={"Servidor de " + name}
                        value={Object.hasOwn(jumps, name) ? jumps[name] : ""}
                        placeholder={defaultHost || "Servidor principal"}
                        onChange={(e) => {
                          const next = { ...jumps, [name]: e.target.value };
                          patch("jump_hosts", next);
                        }}
                      />
                    </label>
                  ))}
                  <section className="extra-host">
                    <input
                      aria-label="Nome do novo grupo"
                      placeholder="Outro grupo"
                      value={extraGroup}
                      onChange={(e) => setExtraGroup(e.target.value)}
                    />
                    <button
                      className="action"
                      disabled={
                        !extraGroup.trim() ||
                        groupNames.includes(extraGroup.trim())
                      }
                      onClick={() => {
                        patch("jump_hosts", {
                          ...jumps,
                          [extraGroup.trim()]: "",
                        });
                        setExtraGroup("");
                      }}
                    >
                      Adicionar grupo
                    </button>
                  </section>
                </details>
                {check(
                  "gui_auto_reconnect",
                  "Reconectar túneis iniciados nesta sessão",
                  prefs?.gui_auto_reconnect,
                )}
                <details className="advanced">
                  <summary>Preferências de arranque e atualização</summary>
                  <label>
                    URL de sincronização
                    <input
                      type="url"
                      autoComplete="off"
                      placeholder={
                        prefs?.has_url
                          ? "Manter endereço guardado"
                          : "https://exemplo.pt/tuneis.csv"
                      }
                      value={String(changes.shared_csv_url ?? "")}
                      onChange={(e) =>
                        patch("shared_csv_url", e.target.value.trim())
                      }
                    />
                  </label>
                  {prefs?.has_url && (
                    <button
                      className="action"
                      onClick={() => patch("shared_csv_url", "")}
                    >
                      Esquecer URL
                    </button>
                  )}
                  <section className="form-grid">
                    <label>
                      Atualizar estado (s)
                      <input
                        type="number"
                        min={1}
                        max={3600}
                        defaultValue={Number(
                          changes.refresh_interval ??
                            prefs?.refresh_interval ??
                            8,
                        )}
                        onChange={(e) =>
                          patch("refresh_interval", Number(e.target.value))
                        }
                      />
                    </label>
                  </section>
                  <label>
                    Grupo inicial
                    <select
                      value={String(
                        changes.default_group ?? prefs?.default_group ?? "",
                      )}
                      onChange={(e) => patch("default_group", e.target.value)}
                    >
                      <option value="">Todos os grupos</option>
                      {[
                        ...new Set(
                          original?.rows.map((r) => r.group).filter(Boolean),
                        ),
                      ].map((group) => (
                        <option key={group}>{group}</option>
                      ))}
                    </select>
                  </label>
                  {check(
                    "pause_on_blur",
                    "Pausar atualização com a janela oculta",
                    prefs?.pause_on_blur,
                  )}
                  {check(
                    "remember",
                    "Usar este CSV no arranque",
                    prefs?.saved_source,
                  )}
                  {check(
                    "autoreload",
                    "Recarregar CSV automaticamente",
                    prefs?.autoreload,
                  )}
                  {check(
                    "dark_mode",
                    "Modo escuro no arranque",
                    original?.dark,
                  )}
                </details>
              </>
            )}
          </>
        )}
      </section>
    </Dialog>
  );
}
