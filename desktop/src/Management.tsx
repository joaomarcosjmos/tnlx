import { t, previewText } from "./i18n";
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
  ShieldCheck,
  Archive,
  FileCheck2,
  MapPinned,
  FileText,
  FolderOpen,
  FileClock,
  FilePlus2,
} from "lucide-react";

const levels = () => ({
  off: [t("Disabled"), t("Exclude this environment from MCP tools and totals.")],
  diagnostic: [t("Diagnostics"), t("Include anonymous totals and run local SSH checks.")],
  read: [t("Read only"), t("Also show service names and connection status.")],
  operate: [t("Operate"), t("Also connect and disconnect with local approval.")],
  manage: [t("Manage"), t("Also edit the local catalog and SSH settings with approval.")],
} as const);
type Access = Record<string, keyof ReturnType<typeof levels>>;

const menu = () => ([
  ["add", t("New tunnel"), Plus],
  ["document", t("Edit CSV"), FilePenLine],
  ["import", t("Import JSON"), FileJson],
  ["pull", t("Sync CSV"), Cloud],
  ["restore", t("Restore backup"), Archive],
  ["mcp", t("MCP permissions"), ShieldCheck],
  ["settings", t("SSH settings"), KeyRound],
  ["export", t("Export port map"), MapPinned],
  ["apex", t("Validate APEX JSON"), FileCheck2],
  ["report", t("Generate HTML report"), FileText],
] as const);
type Mode = (ReturnType<typeof menu>)[number][0] | "menu" | "edit" | "initialize";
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
const agentAdvice = () => ({
  ready:
    t("The agent has keys loaded. Enable this if you use it in the terminal."),
  empty:
    t("The agent is running without keys. Unlock a key in your SSH manager."),
  offline:
    t("The default agent is unavailable. Check that it is running."),
  missing: t("Install ssh-add to check the agent."),
  unknown: t("Could not check the default agent."),
});
type Hosts = {
  ssh_host: string;
  jump_hosts: Record<string, string>;
  aliases?: string[];
  agent_status?: keyof ReturnType<typeof agentAdvice>;
  ssh_agent?: boolean;
};
const fields = () => ({
  group: t("Group"),
  service: t("Service"),
  local_port: t("Local port"),
  remote_ip: t("Destination or IP"),
  remote_port: t("Remote port"),
});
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
      Object.keys(fields()).map((k) => [
        k,
        portFix && k === "local_port"
          ? (task.row?.suggested_port ?? "")
          : (task.row?.[k as keyof ReturnType<typeof fields>] ??
            (k === "group" ? (task.group ?? "") : "")),
      ]),
    ),
  );
  const [changes, setChanges] = useState<Record<string, unknown>>({});
  const patch = (key: string, value: unknown) =>
    setChanges((old) => ({ ...old, [key]: value }));
  const groups = Array.from(new Set([
    ...(original?.rows.map((row) => row.group).filter(Boolean) ?? []),
    ...Object.keys(prefs?.mcp_access ?? {}),
  ]));
  const access: Access = (changes.mcp_access as Access | undefined) ??
    Object.fromEntries(groups.map((group) => [
      group,
      prefs?.mcp_access && Object.hasOwn(prefs.mcp_access, group)
        ? prefs.mcp_access[group]
        : prefs?.mcp_configured ? "off" : "diagnostic",
    ]));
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
              ? t("A port became busy. Select the file again to review conflicts.")
              : describe(e),
          );
          return;
        }
        if (portFix && e === "conflict") {
          setPreview(undefined);
          setError(
            t("This port is no longer available. Choose another local port."),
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
        setOutput(saved.text ?? t("File saved."));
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
    add: t("Set up a connection"),
    mcp: t("Access by environment"),
    settings: t("Server, key and groups"),
    document: t("Edit multiple rows"),
    import: t("Replace the selected CSV"),
    pull: t("Compare with the remote version"),
    restore: t("Recover the previous copy"),
    export: t("Save as Markdown"),
    apex: t("Check JSON files"),
    report: t("Save analysis results"),
  };
  function tool(key: keyof typeof descriptions) {
    const [, name, Icon] = menu().find((item) => item[0] === key)!;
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
        if (payload.protect_urls === false) delete payload.protect_urls;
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
      stage(mode === "mcp" ? "settings" : mode);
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
    ? t("Update catalog")
    : preview
      ? t("Review changes")
      : mode === "edit"
        ? portFix
          ? t("Change local port")
          : t("Edit tunnel")
        : mode === "initialize"
          ? t("Create configuration")
          : (menu().find((item) => item[0] === mode)?.[1] ?? t("Management"));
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
            ? t("Apply update")
            : undefined
          : mode === "menu"
            ? undefined
            : preview
              ? t("Confirm changes")
              : mode === "initialize"
                ? t("Create CSV")
                : mode === "pull"
                  ? t("Fetch and review")
                  : t("Review changes")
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
        (mode === "mcp" && !changes.mcp_access) ||
        (mode === "settings" && (!hosts || hostError)) ||
        (mode === "document" && documents[scope] === undefined)
      }
    >
      <section className="management">
        {changed && <p role="alert">{t(describe("stale"))}</p>}
        {error && <p role="alert">{t(error)}</p>}
        {busy && <p role="status">{t("Processing")}</p>}
        {preview ? (
          <>
            {preview.conflicts ? (
              <>
                <p className="catalog-file">{updateName}</p>
                <div className="catalog-counts">
                  <span>
                    <b>{preview.changes.length}</b>{t("New")}
                  </span>
                  <span>
                    <b>{preview.existing}</b>{t("Duplicates")}
                  </span>
                  <span>
                    <b>{preview.conflicts.length}</b>{t("Conflicts")}
                  </span>
                </div>
                <p className="advice">
                  {preview.preserved === 1
                    ? t("1 existing tunnel preserved.")
                    : preview.preserved + t(" existing tunnels preserved.")}{" "}
                  {preview.changes.length
                    ? t("Only new tunnels will be added to ") + preview.file + "."
                    : t("No new tunnels to add.")}
                </p>
                {preview.conflicts.length > 0 && (
                  <details className="advanced" open>
                    <summary>{t("Skipped conflicts")}</summary>
                    <ul>
                      {preview.conflicts.map((item, i) => (
                        <li key={i}>{previewText(item)}</li>
                      ))}
                    </ul>
                  </details>
                )}
                {preview.changes.length > 0 && <h3>{t("Tunnels to add")}</h3>}
              </>
            ) : (
              <p>
                <strong>{preview.file}</strong>{t(". The previous file is backed up as .bak if it exists.")}
              </p>
            )}
            <ul>
              {preview.changes.map((c, i) => (
                <li key={i}>{previewText(c)}</li>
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
              {t("Back")}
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
                {t("Create an empty tuneis.csv in your TN-LX profile. Existing files are preserved.")}
              </p>
            )}
            {mode === "menu" && (
              <>
                <section className="menu-head">
                  <span>{original?.source}</span>
                  <small>
                    {original?.overlay
                      ? t("With local overlay")
                      : t("Shared CSV")}
                  </small>
                </section>
                <h3>{t("Tunnels and access")}</h3>
                <section className="tools">
                  {tool("add")}
                  {tool("settings")}
                  {tool("mcp")}
                </section>
                <h3>{t("Files")}</h3>
                <section className="tools">
                  <button disabled={busy} onClick={select}>
                    <FolderOpen />
                    <span>
                      {t("Open CSV")}<small>{t("Switch lists for this session")}</small>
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
                <h3>{t("Updates")}</h3>
                <input
                  ref={picker}
                  type="file"
                  hidden
                  aria-label={t("Update file")}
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
                      {t("Update catalog")}
                      <small>{t("Add new tunnels from CSV, TXT or ZIP")}</small>
                    </span>
                  </button>
                  <button disabled={busy} onClick={reload}>
                    <FileClock />
                    <span>
                      {t("Reload CSV")}<small>{t("Keep connections open")}</small>
                    </span>
                  </button>
                  {activeCount > 0 && (
                    <button disabled={busy || changed} onClick={restart}>
                      <Power />
                      <span>
                        {t("Reload and restart")}
                        <small className="warning">
                          {t("Interrupts")}{" "}
                          {activeCount === 1
                            ? "1 connection"
                            : activeCount + t(" connections")}{" "}
                          {t("after confirmation")}
                        </small>
                      </span>
                    </button>
                  )}
                </section>
                <details className="advanced">
                  <summary>{t("TN-LX application")} {appVersion}</summary>
                  {localRequest && updates.status?.enabled !== false ? (
                    <UpdateSettings updates={updates} busy={busy} close={close} />
                  ) : (<>
                  <p className="advice">
                    {localRequest
                      ? t("Automatic updates are disabled for this session.")
                      : t("Check GitHub manually.")}{" "}
                    {t("Your catalog and settings stay on this computer.")}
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
                    {t("Check version")}
                  </button>
                  {release !== undefined && (
                    <p role="status">
                      {release === null
                        ? t("No public release available yet.")
                        : newer
                          ? t("Version ") + release + t(" available.")
                          : t("You already have the latest release or a newer build.")}
                    </p>
                  )}
                  {newer && (
                    <>
                      <p className="advice">
                        {localRequest
                          ? t("End this session and reopen it with the launcher. If the update is unavailable, install the new package using the same profile.")
                          : t("Close TN-LX and run the new installer for your system.")}{" "}
                        {t("Keep a copy of the previous version.")}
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
                        {t("View releases on GitHub")}
                      </button>
                    </>
                  )}
                  </>)}
                </details>
                <details className="advanced">
                  <summary>{t("Restore, export and validate")}</summary>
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
                {t("Destination file")}
                <select
                  value={scope}
                  onChange={(e) => setScope(e.target.value as Tunnel["origin"])}
                >
                  <option value="local">{t("Local (personal overlay)")}</option>
                  <option value="shared">
                    {t("Shared (")}{original?.source})
                  </option>
                </select>
              </label>
            )}
            {mode === "document" && (
              <>
                <p>
                  {t("Save one file at a time. Local settings take precedence over shared settings.")}
                </p>
                <label>
                  {t("CSV contents")}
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
                {scope === "local" ? t("Local overlay") : t("Shared CSV")} /{" "}
                {task.row?.group} / {task.row?.service}
              </p>
            )}
            {(mode === "edit" || mode === "add") && (
              <>
                {portFix && (
                  <p>
                    {t("Choose a free port between 1024 and 65535 to replace port")} {task.row?.local_port}{t(". The shared CSV is preserved.")}
                  </p>
                )}
                <section className="form-grid">
                  {Object.entries(fields())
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
                              remote_ip: "db.example.test",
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
                  {t("On this computer, use")}{" "}
                  <code>localhost:{values.local_port || t("port")}</code> {t("to reach")}{" "}
                  <code>
                    {values.remote_ip || t("destination")}:
                    {values.remote_port || t("port")}
                  </code>{" "}
                  {t("through the SSH server.")}
                </p>
                {task.row?.state === "up" && (
                  <p className="warning">
                    {t("Disconnect this tunnel before saving or removing it.")}
                  </p>
                )}
                {mode === "edit" && !portFix && (
                  <button
                    className="action warning"
                    disabled={busy || changed}
                    onClick={() => stage("remove")}
                  >
                    {t("Remove")}
                  </button>
                )}
              </>
            )}
            {mode === "pull" && (
              <>
                <p>
                  {t("Fetch a CSV and compare it with")} {original?.source}{t(". Local tunnels take precedence.")}
                </p>
                <label>
                  {t("CSV URL")}
                  <input
                    type="url"
                    autoComplete="off"
                    placeholder={
                      prefs?.has_url
                        ? t("Use saved source")
                        : "https://example.test/tuneis.csv"
                    }
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                  />
                </label>
              </>
            )}
            {mode === "restore" && (
              <p>
                {t("Restore the last .bak copy of the selected CSV. Review the differences before saving.")}
              </p>
            )}
            {mode === "import" && (
              <>
                <p>
                  {t("JSON replaces the contents of the selected file. English and Portuguese fields are supported.")}
                </p>
                <label>
                  {t("Open JSON file")}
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
                  {t("Paste JSON")}
                  <textarea
                    rows={7}
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                  />
                </label>
                <button className="action" onClick={() => setText(example)}>
                  {t("Insert example")}
                </button>
              </>
            )}
            {mode === "mcp" && (
              <>
                <p>{t("Choose what assistants can do in each environment on this profile.")}</p>
                {!groups.length && <p>{t("Open a catalog with at least one environment first.")}</p>}
                {groups.map((group, index) => (
                  <section key={group}>
                    <label>
                      {group}
                      <select
                        aria-label={group}
                        aria-describedby={`access-${index}`}
                        value={access[group]}
                        onChange={(event) =>
                          patch("mcp_access", { ...access, [group]: event.target.value })
                        }
                      >
                        {Object.entries(levels()).map(([key, [label]]) => (
                          <option key={key} value={key}>{label}</option>
                        ))}
                      </select>
                    </label>
                    <p className="advice" id={`access-${index}`}>
                      {prefs?.mcp_limits && Object.hasOwn(prefs.mcp_limits, group) && (
                        <strong>{t("Organization limit")} · {levels()[prefs.mcp_limits[group]][0]}<br /></strong>
                      )}
                      {levels()[access[group]][1]}
                    </p>
                  </section>
                ))}
                <p className="advice">
                  {t("Client restrictions still apply. Saving replaces inherited permissions. Reconnect the MCP client to refresh its tools. Access reductions apply immediately.")}
                </p>
              </>
            )}
            {mode === "settings" && hosts && (
              <>
                <label>
                  {t("SSH server")}
                  <input
                    aria-describedby="host-advice"
                    autoComplete="off"
                    placeholder="user@bastion.example.test"
                    value={String(changes.ssh_host ?? hosts.ssh_host)}
                    onChange={(e) => patch("ssh_host", e.target.value)}
                  />
                </label>
                <p id="host-advice" className="advice">
                  {t("Enter the destination you normally type after")} <code>ssh</code>{t(". Use an OpenSSH alias or")}{" "}
                  <code>user@server</code>.
                </p>
                {hosts.aliases?.length ? (
                  <section className="suggestions" aria-label={t("OpenSSH profiles")}>
                    <span>{t("OpenSSH profiles")}</span>
                    {hosts.aliases.length <= 3 ? (
                      hosts.aliases.map((alias) => (
                        <button
                          key={alias}
                          className="action"
                          type="button"
                          onClick={() => patch("ssh_host", alias)}
                        >
                          {t("Use")} {alias}
                        </button>
                      ))
                    ) : (
                      <select
                        aria-label={t("Choose OpenSSH profile")}
                        value=""
                        onChange={(e) => patch("ssh_host", e.target.value)}
                      >
                        <option disabled value="">
                          {t("Choose profile")}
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
                    aria-label={t("Server examples")}
                  >
                    <span>{t("Examples")}</span>
                    <code>lab-jump</code>
                    <code>ana@bastion.example.test</code>
                  </section>
                )}
                {hostError && (
                  <p role="alert">
                    {t("Enter only the destination, without the ssh command, spaces or options.")}
                  </p>
                )}
                {suggestedHost && (
                  <button
                    className="action"
                    onClick={() => patch("ssh_host", suggestedHost)}
                  >
                    {t("Use")} {suggestedHost}
                  </button>
                )}
                {check("ssh_agent", t("Use SSH agent"), hosts.ssh_agent)}
                <p className="advice">
                  {agentAdvice()[hosts.agent_status ?? "unknown"]} {t("This setting applies to all groups in this profile.")}
                </p>
                <label>
                  {t("SSH key")}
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
                        ? t("Keep configured key")
                        : t("Use OpenSSH configuration")}
                    </option>
                    <option value="choose">{t("Choose file during review")}</option>
                    {prefs?.has_identity && (
                      <option value="remove">{t("Remove key reference")}</option>
                    )}
                  </select>
                </label>
                <p className="advice">
                  {changes.remove_identity
                    ? t("The key file will be preserved.")
                    : changes.choose_identity
                      ? t("During review, select your private key, such as id_ed25519. The .pub file contains your public key.")
                      : t("Unlock protected keys in your agent before connecting. Selecting a file limits which identities the agent can offer.")}
                </p>
                <details className="advanced">
                  <summary>{t("Servers by group")}</summary>
                  <p className="advice">
                    {t("Enter only groups using a different bastion. Leave blank to use the default server.")}
                  </p>
                  {groupNames.map((name) => (
                    <label key={name}>
                      {name}
                      <small>
                        {Object.hasOwn(jumps, name) && jumps[name].trim()
                          ? t("Custom server")
                          : t("Inherited (") +
                            (defaultHost || t("Not configured")) +
                            ")"}
                      </small>
                      <input
                        aria-label={t("Server for ") + name}
                        value={Object.hasOwn(jumps, name) ? jumps[name] : ""}
                        placeholder={defaultHost || t("Default server")}
                        onChange={(e) => {
                          const next = { ...jumps, [name]: e.target.value };
                          patch("jump_hosts", next);
                        }}
                      />
                    </label>
                  ))}
                  <section className="extra-host">
                    <input
                      aria-label={t("New group name")}
                      placeholder={t("Another group")}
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
                      {t("Add group")}
                    </button>
                  </section>
                </details>
                {check(
                  "gui_auto_reconnect",
                  t("Reconnect tunnels started this session"),
                  prefs?.gui_auto_reconnect,
                )}
                <details className="advanced">
                  <summary>{t("Startup and refresh settings")}</summary>
                  <label>
                    {t("Sync URL")}
                    <input
                      type="url"
                      autoComplete="off"
                      placeholder={
                        prefs?.has_url
                          ? t("Keep saved address")
                          : "https://example.test/tuneis.csv"
                      }
                      value={String(changes.shared_csv_url ?? "")}
                      onChange={(e) =>
                        patch("shared_csv_url", e.target.value.trim())
                      }
                    />
                  </label>
                  {prefs?.protect_urls ? (
                    <p className="advice">{t("Saved URLs use the system keychain")}</p>
                  ) : check("protect_urls", t("Protect saved URLs in the system keychain"))}
                  {prefs?.has_url && (
                    <button
                      className="action"
                      onClick={() => patch("shared_csv_url", "")}
                    >
                      {t("Forget URL")}
                    </button>
                  )}
                  <section className="form-grid">
                    <label>
                      {t("Refresh status (s)")}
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
                    {t("Startup group")}
                    <select
                      value={String(
                        changes.default_group ?? prefs?.default_group ?? "",
                      )}
                      onChange={(e) => patch("default_group", e.target.value)}
                    >
                      <option value="">{t("All groups")}</option>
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
                    t("Pause refresh when the window is hidden"),
                    prefs?.pause_on_blur,
                  )}
                  {check(
                    "remember",
                    t("Use this CSV at startup"),
                    prefs?.saved_source,
                  )}
                  {check(
                    "autoreload",
                    t("Reload CSV automatically"),
                    prefs?.autoreload,
                  )}
                  {check(
                    "dark_mode",
                    t("Dark mode at startup"),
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
