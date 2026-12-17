import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { version as appVersion } from "../package.json";
import { getCurrentWindow } from "@tauri-apps/api/window";
import {
  Activity,
  Radio,
  Power,
  TriangleAlert,
  PanelLeft,
  CirclePause,
  FileText,
  Folder,
  CircleHelp,
  Palette,
  X,
  LayoutGrid,
  Moon,
  Waves,
  FileClock,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  DoorOpen,
  Square,
  Plus,
  Sun,
  Unplug,
} from "lucide-react";
import { Logo, LiquidWave } from "./Artwork";
import type { AddressFormat } from "./LocalAddress";
import { TunnelList, labels } from "./TunnelList";
import { type Panel, TunnelActions, Dialog } from "./TunnelActions";
import {
  type Target,
  type Status,
  type Tunnel,
  type Operation,
} from "./engine";
import { useTunnels, outcome } from "./useTunnels";
import { Management, type Task } from "./Management";
import { key, messages } from "./engine";
import "./management.css";
import { Help } from "./Help";
import { Tour, useTour } from "./Tour";
import { PrivateCatalog } from "./PrivateCatalog";
import { UpdateButton, UpdateNotice, useUpdates } from "./UpdateNotice";
import { localRequest } from "./local";

const cards = [
  ["up", "Ativos", Radio],
  ["down", "Inativos", Power],
  ["conflict", "Conflitos", TriangleAlert],
] as const;
const filters: [string, string][] = [
  ["", "Todos"],
  ["invalid", "Inválidos"],
  ["unknown", "Indisponíveis"],
  ["external", "Externos"],
  ["pending", "A verificar"],
];
function statusOf(r: Tunnel) {
  return r.external
    ? "external"
    : r.starting || r.unverified || r.reconnecting
      ? "pending"
      : r.state;
}

export default function App() {
  const [closed, setClosed] = useState(false);
  useEffect(() => {
    if (!localRequest || closed) return;
    const timer = setInterval(() => {
      void localRequest?.("heartbeat").catch(() => {});
    }, 45000);
    return () => clearInterval(timer);
  }, [closed]);
  if (closed)
    return (
      <div className="workspace">
        <p className="message">
          Sessão local encerrada. Pode fechar este separador.
        </p>
      </div>
    );
  return <Workspace onExit={() => setClosed(true)} />;
}
function Workspace({ onExit }: { onExit: () => void }) {
  const {
    catalog,
    busy,
    error,
    updated,
    progress,
    cancelBatch,
    events,
    clear,
    refresh,
    select,
    checkConfig,
    act,
    exclusive,
    apply,
  } = useTunnels();
  const updates = useUpdates(localRequest, onExit);
  const tour = useTour();
  const [help, setHelp] = useState(false);
  const [appearance, setAppearance] = useState(false);
  const [group, setGroup] = useState("");
  const initialGroup = catalog?.settings?.default_group;
  useLayoutEffect(() => {
    setGroup(initialGroup ?? "");
  }, [initialGroup, catalog?.profile, catalog?.source]);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [glass, setGlass] = useState(true);
  const [theme, setTheme] = useState<"midnight" | "blue" | "light">();
  const [paused, setPaused] = useState(false);
  const [compact, setCompact] = useState(false);
  const [reduced, setReduced] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [panel, setPanel] = useState<Panel>();
  const addressFormats = useRef(new Map<string, AddressFormat>());
  const [notice, setNotice] = useState("");
  const [task, setTask] = useState<Task>();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  useLayoutEffect(() => {
    setSelected((previous) => (previous.size ? new Set<string>() : previous));
  }, [catalog?.revision, group, status, query]);
  const toggle = (items: Tunnel[], checked: boolean) =>
    setSelected((prev) => {
      const next = new Set(prev);
      for (const row of items) {
        if (checked) next.add(key(row));
        else next.delete(key(row));
      }
      return next;
    });
  const rows = catalog?.rows ?? [];
  const groups = [...new Set(rows.map((r) => r.group).filter(Boolean))];
  const pool = rows.filter((r) => !group || r.group === group);
  const visible = pool.filter((r) =>
    [r.group, r.service, r.local_port, r.remote_ip, r.remote_port]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  const counts = new Map<string, number>();
  for (const row of visible) {
    const state = statusOf(row);
    counts.set(state, (counts.get(state) ?? 0) + 1);
  }
  const shown = visible.filter((r) => !status || status === statusOf(r));
  const revision = error ? "" : (catalog?.revision ?? "");
  const locked = busy || !revision;
  const still = paused || reduced;
  const palette = theme ?? (catalog?.dark === false ? "light" : "midnight");
  const close = () => setPanel(undefined);
  const clearFilters = () => {
    setQuery("");
    setStatus("");
  };
  const home = () => {
    setGroup("");
    clearFilters();
  };
  const choose = (kind: "profile" | "csv") => {
    close();
    select(kind, () => {
      home();
      setTheme(undefined);
    });
  };
  const guard = useRef(false);
  guard.current =
    busy ||
    Boolean(error) ||
    !catalog ||
    rows.some((r) => r.state === "up" || r.state === "unknown");
  useEffect(() => {
    if (!("__TAURI_INTERNALS__" in window)) return;
    const off = getCurrentWindow().onCloseRequested((e) => {
      if (guard.current) {
        e.preventDefault();
        setPanel({ type: "exit" });
      }
    });
    return () => {
      void off.then((fn) => fn());
    };
  }, []);
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => setReduced(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 2600);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (catalog && group && !catalog.rows.some((r) => r.group === group))
      setGroup("");
  }, [catalog, group]);
  function run(op: Operation, rev: string, targets: Target[]) {
    close();
    act(op, rev, targets, (items) => {
      setSelected(new Set());
      if (
        items.length === 1 &&
        ["started", "stopped", "noop"].includes(items[0].action)
      ) {
        setNotice(items[0].service + ". " + outcome(items[0]));
      } else setPanel({ type: "results", items, revision: rev, op });
    });
  }
  function confirm(op: Operation, targets: Tunnel[]) {
    if (op === "check") {
      run(op, revision, targets);
      return;
    }
    setPanel({
      type: "confirm",
      targets,
      op,
      revision,
      hidden: targets.filter((r) => !shown.includes(r)).length,
    });
  }
  const resetFilter = (s: string) => setStatus(status === s ? "" : s);

  const canStop = (r: Tunnel) =>
    !r.external && (r.state === "up" || !!r.reconnecting);
  const disconnect = pool.filter(canStop);
  const stoppable = rows.filter(canStop);
  const allUp = rows.filter((r) => r.state === "up" && !r.external);
  const picked = shown.filter((r) => selected.has(key(r)));
  const pickedUp = picked.filter(canStop);
  const pickedDown = picked.filter(
    (r) => r.state === "down" && !r.reconnecting,
  );
  const testable = picked.filter((r) => r.state === "down" || r.state === "up");
  const reload = () => {
    setTask(undefined);
    void refresh(true);
  };
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (updates.confirming || panel || task || appearance || help || tour.open || busy || e.repeat)
        return;
      const shortcut = e.ctrlKey || e.metaKey;
      const char = e.key.toLowerCase();
      if (e.key === "F1") setHelp(true);
      else if (e.key === "F5" || (shortcut && char === "r")) reload();
      else if (shortcut && char === "k")
        document.querySelector<HTMLInputElement>(".search input")?.focus();
      else if (shortcut && char === "o") choose("csv");
      else if (shortcut && char === "," && !locked)
        setTask({ mode: "settings" });
      else if (shortcut && char === "q") setPanel({ type: "exit" });
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  });
  async function copy(value: string, format: "port" | "url") {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(
        format === "url"
          ? "URL copiada. " + value
          : "Porta " + value + " copiada",
      );
    } catch {
      setNotice(
        format === "url"
          ? "Não foi possível copiar a URL."
          : "Não foi possível copiar a porta " + value,
      );
    }
  }
  return (
    <div
      className={[
        "workspace",
        glass ? "glass" : "",
        still ? "still" : "",
        palette,
        compact ? "compact" : "",
      ].join(" ")}
    >
      <aside>
        <div className={updates.version ? "brand has-update" : "brand"}>
          <Logo />
          <span>
            TN-LX<small className="brand-version">v{appVersion}</small>
            <UpdateButton updates={updates} busy={busy || !!panel || !!task} />
          </span>
          <button
            className="collapse"
            aria-label={compact ? "Expandir menu" : "Recolher menu"}
            onClick={() => setCompact(!compact)}
          >
            <PanelLeft size={16} />
          </button>
        </div>
        <div className="small">AMBIENTES</div>
        <div id="groups">
          {["", ...groups].map((g) => {
            const list = rows.filter((r) => !g || r.group === g),
              name = g || "Todos";
            return (
              <button
                key={g}
                aria-pressed={group === g}
                title={name}
                onClick={() => setGroup(g)}
              >
                {g ? <Folder size={17} /> : <LayoutGrid size={17} />}
                <span>{name}</span>
                {g && <small>{list.length}</small>}
              </button>
            );
          })}
        </div>
        <div className="small">FERRAMENTAS</div>
        <nav>
          {" "}
          <button
            onClick={() => setPanel({ type: "activity" })}
            aria-label="Atividade"
          >
            <Activity size={18} />
            <span>Atividade</span>
          </button>
          <button
            disabled={locked}
            onClick={() =>
              checkConfig((checks) => setPanel({ type: "diagnostics", checks }))
            }
            aria-label="Diagnóstico"
          >
            <ShieldCheck size={18} />
            <span>Diagnóstico</span>
          </button>
          <button
            aria-label="Gestão"
            disabled={locked}
            onClick={() => setTask({ mode: "menu", group })}
          >
            <SlidersHorizontal size={18} />
            <span>Gestão</span>
          </button>
          <button
            aria-label="Aparência"
            title="Aparência"
            onClick={() => setAppearance(true)}
          >
            <Palette size={18} />
            <span>Aparência</span>
          </button>
          <button
            aria-label="Ajuda e tour"
            title="Ajuda e tour (F1)"
            onClick={() => setHelp(true)}
          >
            <CircleHelp size={18} />
            <span>Ajuda e tour</span>
          </button>
          {localRequest && (
            <button
              aria-label="Sair da sessão local"
              onClick={() => setPanel({ type: "exit" })}
            >
              <DoorOpen size={18} />
              <span>Sair da sessão</span>
            </button>
          )}
        </nav>
        <div className="fill" />
        <button
          className="file"
          aria-label="Escolher origem"
          title="Escolher origem"
          onClick={() => setPanel({ type: "source" })}
        >
          <FileText size={18} />
          <div>
            {catalog?.source ?? "Escolher origem"}
            <small>
              {catalog?.overlay ? "Sobreposição local" : catalog?.profile}
            </small>
          </div>
        </button>
      </aside>
      <main>
        <header>
          <h1>Túneis {group && <span>{group}</span>}</h1>
          <div className="appearance">
            <button
              className="refresh"
              title="Recarregar CSV e estado (F5)"
              aria-label="Recarregar"
              disabled={busy}
              onClick={reload}
            >
              <FileClock size={16} />
              <span>Recarregar</span>
            </button>
            {!!rows.length && (
              <button
                className="metal"
                disabled={locked}
                onClick={() => setTask({ mode: "add", group })}
              >
                <Plus size={16} />
                Novo túnel
              </button>
            )}
          </div>
        </header>
        {localRequest && (
          <UpdateNotice updates={updates} busy={busy}
            hidden={!!task || !!panel || appearance || help || tour.open}
            active={rows.filter(r => !r.external && (r.state === "up" || r.starting || r.reconnecting)).length} />
        )}
        {localRequest && (revision || (!catalog && error === messages.missing)) && !task && (
          <PrivateCatalog revision={revision} busy={busy || !!panel} request={localRequest}
            apply={next => { apply(next); setNotice("Catálogo atualizado. Configurações preservadas."); }}
            exclusive={exclusive} />
        )}
        {error && (
          <div className="message" role="alert">
            <p>{error}</p>
            {error === messages.missing && (
              <button
                disabled={busy}
                onClick={() => setTask({ mode: "initialize" })}
              >
                Criar configuração
              </button>
            )}
            <button disabled={busy} onClick={() => void refresh(true)}>
              Tentar novamente
            </button>
            <button disabled={busy} onClick={() => choose("csv")}>
              Escolher CSV
            </button>
            <button disabled={busy} onClick={() => choose("profile")}>
              Escolher perfil
            </button>
          </div>
        )}
        {!catalog && !error && <p role="status">A carregar a configuração</p>}
        {catalog && !error && (
          <>
            {!!rows.length && (
              <>
                <div
                  className="status-cards"
                  role="group"
                  aria-label="Resumo dos túneis"
                >
                  {cards.map(([id, label, Icon]) => (
                    <button
                      key={id}
                      className={"status-card card-" + id}
                      aria-pressed={status === id}
                      onClick={() => resetFilter(id)}
                      onPointerMove={
                        glass && !still
                          ? (event) => {
                              const el = event.currentTarget;
                              const box = el.getBoundingClientRect();
                              el.style.setProperty(
                                "--glint-x",
                                event.clientX - box.left + "px",
                              );
                              el.style.setProperty(
                                "--glint-y",
                                event.clientY - box.top + "px",
                              );
                            }
                          : undefined
                      }
                    >
                      {glass && <LiquidWave id={"ribbon-" + id} />}
                      <span>
                        <Icon size={18} strokeWidth={2} />
                        {label}
                      </span>
                      <strong>{counts.get(id) ?? 0}</strong>
                    </button>
                  ))}
                </div>
                <div className="controls">
                  <label className="search">
                    <Search size={16} />
                    <input
                      aria-label="Pesquisar por serviço, grupo ou porta"
                      type="search"
                      maxLength={256}
                      placeholder="Pesquisar serviço ou porta"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                    />
                    {!query && (
                      <kbd>
                        {/Mac/.test(navigator.platform) ? "⌘ K" : "Ctrl K"}
                      </kbd>
                    )}
                  </label>
                  <div
                    className="summary"
                    role="group"
                    aria-label="Filtrar por estado"
                  >
                    {filters.map(([s, name]) => {
                      const count = s ? (counts.get(s) ?? 0) : visible.length;
                      if (s && !count && status !== s) return null;
                      return (
                        <button
                          key={s}
                          aria-label={
                            s ? undefined : "Mostrar todos os estados"
                          }
                          aria-pressed={status === s}
                          onClick={() => resetFilter(s)}
                        >
                          <span>{name}</span>
                          <small>{count}</small>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </>
            )}
            {catalog.settings && !catalog.settings.has_host && (
              <button
                className="hint"
                onClick={() => setTask({ mode: "settings" })}
              >
                Configurar servidor SSH
              </button>
            )}

            {!rows.length ? (
              <div className="message">
                Sem configuração neste ficheiro.{" "}
                <button onClick={() => setTask({ mode: "add" })}>
                  Novo túnel
                </button>
                <button onClick={() => setTask({ mode: "import" })}>
                  Importar JSON
                </button>
                <button onClick={() => choose("csv")}>Escolher CSV</button>
              </div>
            ) : (
              <div className="table">
                {progress && (
                  <div className="bulk-select">
                    <span role="status">
                      {progress.done} de {progress.total} concluídos
                    </span>
                    <progress max={progress.total} value={progress.done} />
                    <button disabled={progress.cancelled} onClick={cancelBatch}>
                      {progress.cancelled ? "A cancelar" : "Cancelar restantes"}
                    </button>
                  </div>
                )}
                {!progress && !!picked.length && (
                  <div className="bulk-select">
                    <button
                      aria-label="Limpar seleção"
                      title="Limpar seleção"
                      onClick={() => setSelected(new Set())}
                    >
                      {picked.length}{" "}
                      {picked.length === 1 ? "selecionado" : "selecionados"}{" "}
                      <X size={14} />
                    </button>
                    <button
                      disabled={locked || !pickedDown.length}
                      onClick={() => confirm("up", pickedDown)}
                    >
                      Ligar selecionados
                    </button>
                    <button
                      disabled={locked || !pickedUp.length}
                      onClick={() => confirm("down", pickedUp)}
                    >
                      Desligar selecionados
                    </button>
                    <button
                      disabled={locked || !testable.length}
                      onClick={() => confirm("check", testable)}
                    >
                      Testar TCP
                    </button>
                  </div>
                )}
                <TunnelList
                  selected={selected}
                  toggle={toggle}
                  grouped={!!group}
                  rows={shown}
                  locked={locked}
                  clear={clearFilters}
                  copy={copy}
                  address={(row) => {
                    const id = JSON.stringify([
                      revision,
                      row.group,
                      row.service,
                    ]);
                    setPanel({
                      type: "address",
                      row,
                      revision,
                      initial: addressFormats.current.get(id),
                      remember: (format) => {
                        addressFormats.current.set(id, format);
                      },
                    });
                  }}
                  detail={(row) => setPanel({ type: "detail", row })}
                  confirm={(r) => confirm(canStop(r) ? "down" : "up", [r])}
                />
              </div>
            )}
            <footer>
              <span>
                {catalog.assisted && (
                  <b
                    className="assisted"
                    title="Estado atualizado a cada dois segundos com a lista visível"
                  >
                    Modo assistido
                  </b>
                )}
                {busy ? "A processar" : "Atualizado às " + updated}
              </span>
              {!group &&
                !query &&
                !status &&
                !picked.length &&
                stoppable.length > 0 && (
                  <button
                    disabled={locked}
                    onClick={() => confirm("down", stoppable)}
                  >
                    <Square size={13} />
                    Parar todos
                  </button>
                )}
              {group &&
                !query &&
                !status &&
                !picked.length &&
                disconnect.length > 0 && (
                  <button
                    disabled={locked || !disconnect.length}
                    onClick={() => confirm("down", disconnect)}
                  >
                    <Unplug size={15} />
                    Desligar grupo
                  </button>
                )}
            </footer>
          </>
        )}
      </main>
      {appearance && (
        <Dialog title="Aparência" close={() => setAppearance(false)}>
          <section className="look">
            <div className="palettes" role="group" aria-label="Tema da sessão">
              {(
                [
                  ["midnight", "Meia-noite", Moon],
                  ["blue", "Azul", Palette],
                  ["light", "Claro", Sun],
                ] as const
              ).map(([id, label, Icon]) => (
                <button
                  key={id}
                  aria-pressed={palette === id}
                  onClick={() => setTheme(id)}
                >
                  <i className={"swatch-" + id}>
                    <Icon size={16} />
                  </i>
                  {label}
                </button>
              ))}
            </div>
            <button
              className="glass-toggle"
              aria-pressed={glass}
              onClick={() => setGlass(!glass)}
            >
              <span>Liquid Glass</span>
              <i aria-hidden="true" />
            </button>
            <button
              aria-label={still ? "Retomar animações" : "Pausar animações"}
              disabled={reduced}
              onClick={() => setPaused(!paused)}
            >
              {still ? <Waves size={18} /> : <CirclePause size={18} />}
              {reduced
                ? "Movimento reduzido pelo sistema"
                : still
                  ? "Retomar animações"
                  : "Pausar animações"}
            </button>
          </section>
        </Dialog>
      )}
      {help && (
        <Help
          ready={!!revision}
          missing={error === messages.missing}
          busy={busy}
          close={() => setHelp(false)}
          replay={() => {
            setHelp(false);
            tour.show();
          }}
          start={(mode) => {
            setHelp(false);
            if (mode === "csv") choose("csv");
            else setTask({ mode, group });
          }}
        />
      )}
      {tour.open &&
        !help &&
        !panel &&
        !task &&
        !appearance &&
        (catalog || error) && (
          <Tour
            key={revision ? (rows.length ? "ready" : "empty") : "setup"}
            ready={!!revision}
            empty={!rows.length}
            dismiss={tour.dismiss}
            help={() => {
              tour.dismiss();
              setHelp(true);
            }}
          />
        )}
      {task && (
        <Management
          updates={updates}
          task={task}
          catalog={catalog}
          busy={busy}
          close={() => setTask(undefined)}
          apply={(next) => {
            apply(next);
            setTask(undefined);
            setTheme(undefined);
            setNotice("Alterações guardadas");
          }}
          select={() => {
            setTask(undefined);
            choose("csv");
          }}
          reload={reload}
          restart={() => {
            setTask(undefined);
            confirm("restart", allUp);
          }}
          exclusive={exclusive}
        />
      )}
      {panel && (
        <TunnelActions
          key={panel.type}
          panel={panel}
          edit={(row, portFix) => {
            close();
            setTask({ mode: "edit", row, portFix });
          }}
          close={close}
          run={run}
          revision={revision}
          rows={rows}
          busy={busy}
          retry={confirm}
          events={events}
          clear={() => {
            clear();
            close();
          }}
          select={choose}
          exit={async () => {
            if (!localRequest) {
              await getCurrentWindow().destroy();
              return;
            }
            try {
              await localRequest("shutdown");
              sessionStorage.removeItem("tnlx-session");
              onExit();
            } catch {
              close();
              setNotice(
                "Sem resposta do processo local. Confirme se a sessão terminou.",
              );
            }
          }}
        />
      )}
      {notice && (
        <div id="msg" role="status">
          {notice}
        </div>
      )}
    </div>
  );
}
