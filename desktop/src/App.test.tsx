import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { invoke } from "@tauri-apps/api/core";
import App from "./App";
import { version } from "../package.json";
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
const mock = vi.mocked(invoke);
it("shows the running version beside the sidebar brand", async () => {
  render(<App />);
  await screen.findByText("Cache");
  const brand = screen.getByText("TN-LX");
  expect(brand.closest("aside")).toBeTruthy();
  expect(screen.getByText("v" + version).parentElement).toBe(brand);
});
it("offers the host from a simple SSH command without applying it automatically", async () => {
  render(<App />);
  await screen.findByText("Cache");
  mock.mockResolvedValueOnce({ ok: true, ssh_host: "", jump_hosts: {} });
  fireEvent.keyDown(window, { ctrlKey: true, key: "," });
  const field = await screen.findByLabelText("Servidor SSH");
  fireEvent.change(field, { target: { value: "ssh ana@lab.test" } });
  expect(
    (screen.getByText("Rever alterações") as HTMLButtonElement).disabled,
  ).toBe(true);
  fireEvent.click(screen.getByText("Usar ana@lab.test"));
  expect((field as HTMLInputElement).value).toBe("ana@lab.test");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot", "tools"]);
});
it("guides the creation of a first service in an empty CSV", async () => {
  localStorage.clear();
  mock.mockResolvedValue({ ...snapshot, rows: [] });
  render(<App />);
  await screen.findByText("Saltar tour");
  expect(screen.getByText("Adiciona um serviço")).toBeTruthy();
  expect(screen.queryByText("Filtra por estado")).toBeNull();
});
it("includes pending reconnections in Stop all", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...rows[0], reconnecting: true }],
  });
  render(<App />);
  await screen.findByText("DB");
  fireEvent.click(screen.getByText("Parar todos"));
  expect(screen.getByRole("button", { name: "Desligar 1 túnel" })).toBeTruthy();
});
it("loads and previews the selected CSV layer", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Gestão"));
  mock.mockResolvedValueOnce({ ok: true, text: "LAB;DB;1234;db.test;22" });
  fireEvent.click(screen.getByText("Editar CSV"));
  const field = await screen.findByDisplayValue("LAB;DB;1234;db.test;22");
  fireEvent.change(field, { target: { value: "LAB;DB;5555;db.test;22" } });
  mock.mockResolvedValueOnce({
    ok: true,
    token: "one",
    file: "demo.csv",
    changes: ["Alterar LAB / DB"],
  });
  fireEvent.click(screen.getByText("Rever alterações"));
  await screen.findByText("Alterar LAB / DB");
  expect(mock).toHaveBeenCalledWith("prepare", {
    kind: "document",
    revision: "r",
    payload: { scope: "shared", text: "LAB;DB;5555;db.test;22" },
  });
});
it("offers a separate, cancellable reload with restart", async () => {
  mock.mockResolvedValue({ ...snapshot, rows: [{ ...rows[0], state: "up" }] });
  render(<App />);
  await screen.findByText("DB");
  fireEvent.keyDown(window, { key: "F5" });
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByLabelText("Gestão"));
  expect(screen.getByText("Editar CSV")).toBeTruthy();
  fireEvent.click(screen.getByText("Recarregar e reiniciar"));
  expect(
    await screen.findByRole("button", { name: "Reiniciar 1 túnel" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByText("Cancelar"));
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("refreshes explicitly and selects individual services", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByRole("button", { name: "Recarregar" }));
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByLabelText("Selecionar DB LAB"));
  fireEvent.click(screen.getByText("Ligar selecionados"));
  expect(screen.getByRole("button", { name: "Ligar 1 túnel" })).toBeTruthy();
  fireEvent.click(screen.getByText("Cancelar"));
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("previews a removal before the explicit write", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByText("DB"));
  fireEvent.click(screen.getByLabelText("Editar DB LAB"));
  mock.mockResolvedValueOnce({
    ok: true,
    token: "test",
    file: "demo.csv",
    changes: ["Remover LAB / DB"],
  });
  fireEvent.click(screen.getByText("Remover"));
  await screen.findByText("Remover LAB / DB");
  expect(mock.mock.calls.some(([cmd]) => cmd === "commit")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Confirmar alterações" }));
  await waitFor(() =>
    expect(mock).toHaveBeenCalledWith("commit", { token: "test" }),
  );
});
it("exposes all-group stop and the original management tools", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: rows.map((r) => ({ ...r, state: "up" })),
  });
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByText("Parar todos"));
  expect(
    screen.getByRole("button", { name: "Desligar 3 túneis" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByText("Cancelar"));
  fireEvent.click(screen.getByLabelText("Gestão"));
  for (const name of [
    "Novo túnel",
    "Importar JSON",
    "Sincronizar CSV",
    "Configuração SSH",
    "Restaurar cópia",
  ])
    expect(screen.getAllByText(name).length).toBeGreaterThan(0);
});
const rows = ["DB", "Cache", "API"].map((service, i) => ({
  service,
  group: i === 2 ? "TST" : "LAB",
  local_port: String(4400 + i),
  remote_ip: "db.test",
  remote_port: "22",
  origin: "shared",
  state: i === 2 ? "conflict" : "down",
}));
const snapshot = {
  ok: true,
  source: "demo.csv",
  revision: "r",
  rows,
  overlay: false,
  dark: true,
};
beforeEach(() => {
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k),
    setItem: (k: string, v: string) => store.set(k, v),
    clear: () => store.clear(),
  });
  localStorage.setItem("tnlx-tour-v1", "seen");
  // jsdom does not implement native modal dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  });
  mock.mockResolvedValue(snapshot);
});
afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  cleanup();
  vi.resetAllMocks();
});
it("reports partial failures for visible targets", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByRole("button", { name: /^LAB/ }));
  fireEvent.click(screen.getByLabelText("Selecionar visíveis"));
  fireEvent.click(screen.getByText("Ligar selecionados"));
  mock.mockResolvedValueOnce({
    ok: true,
    results: [
      { ...rows[0], action: "started" },
      { ...rows[1], action: "failed", reason: "ssh" },
    ],
  });
  fireEvent.click(screen.getByRole("button", { name: "Ligar 2 túneis" }));
  await waitFor(() =>
    expect(mock).toHaveBeenCalledWith("operate", {
      op: "up",
      revision: "r",
      targets: [
        { group: "LAB", service: "DB" },
        { group: "LAB", service: "Cache" },
      ],
    }),
  );
  expect(await screen.findByText("Repetir falhas")).toBeTruthy();
});
it("offers recovery on failure and never retries a mutation", async () => {
  mock.mockRejectedValueOnce("offline");
  render(<App />);
  fireEvent.click(await screen.findByText("Tentar novamente"));
  await screen.findByText("Cache");
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("distinguishes an empty file from an empty search and locks conflicts", async () => {
  render(<App />);
  await screen.findByText("Cache");
  expect(screen.queryByLabelText("Desligar API TST")).toBeNull();
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "absent" },
  });
  expect(screen.getByText("Sem resultados")).toBeTruthy();
  fireEvent.click(screen.getByText("Limpar filtros"));
  expect(screen.getByText("Cache")).toBeTruthy();
});

it("keeps the active profile and filters on cancellation, including during a poll", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "Cache" },
  });
  let finish!: (value: unknown) => void;
  mock
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    )
    .mockResolvedValueOnce(null);
  fireEvent(window, new Event("focus"));
  fireEvent.click(screen.getByLabelText("Escolher origem"));
  fireEvent.click(screen.getByText("Escolher CSV"));
  finish(snapshot);
  await waitFor(() =>
    expect(mock).toHaveBeenCalledWith("select_source", { kind: "csv" }),
  );
  expect(screen.getByText("Cache")).toBeTruthy();
  expect(screen.queryByText("DB")).toBeNull();
});

it("rejects confirmation if an identical tunnel was replaced during refresh", async () => {
  const active = { ...rows[0], state: "up", instance: "first" };
  mock.mockResolvedValueOnce({ ...snapshot, rows: [active] });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Desligar DB LAB"));
  mock.mockResolvedValueOnce({
    ...snapshot,
    rows: [{ ...active, instance: "second" }],
  });
  fireEvent(window, new Event("focus"));
  await screen.findByText(/seleção mudou/);
  expect(
    (
      screen.getByRole("button", {
        name: "Desligar 1 túnel",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
});

it("retains configuration and disables effects when reduced motion is requested", async () => {
  vi.mocked(window.matchMedia).mockReturnValue({
    ...window.matchMedia(""),
    matches: true,
  });
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Aparência"));
  expect(
    (screen.getByLabelText("Retomar animações") as HTMLButtonElement).disabled,
  ).toBe(true);
  fireEvent.click(screen.getByText("Liquid Glass"));
  fireEvent.click(screen.getByRole("button", { name: "Claro" }));
  expect(screen.getByText("Cache")).toBeTruthy();
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});

it("filters one list from the status cards and clears the active filter", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...rows[0], state: "up" }, rows[1], rows[2]],
  });
  render(<App />);
  await screen.findByText("Cache");
  expect(screen.queryByText(/^Túneis ativos/)).toBeNull();
  fireEvent.click(screen.getByText("Ativos"));
  expect(screen.queryByText("Cache")).toBeNull();
  expect(screen.getByLabelText("Desligar DB LAB")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Mostrar todos os estados"));
  expect(screen.getByText("Cache")).toBeTruthy();
  expect(screen.queryByLabelText("Estado")).toBeNull();
});
it("explains SSH and edits hosts by group without losing other assignments", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Gestão"));
  expect(screen.getByText(/Mantém as ligações/)).toBeTruthy();
  expect(screen.queryByText("Recarregar e reiniciar")).toBeNull();
  mock.mockResolvedValueOnce({
    ok: true,
    ssh_host: "myhost",
    jump_hosts: { OLD: "backup" },
  });
  fireEvent.click(screen.getByText("Configuração SSH"));
  await screen.findByText(/utilizador@servidor/);
  expect(screen.queryByText(/por grupo em JSON/)).toBeNull();
  fireEvent.click(screen.getByText("Servidores por grupo"));
  fireEvent.change(screen.getByLabelText("Servidor de LAB"), {
    target: { value: "new-host" },
  });
  mock.mockResolvedValueOnce({
    ok: true,
    token: "one",
    file: "app_config.json",
    changes: ["Bastiões por grupo"],
  });
  fireEvent.click(screen.getByText("Rever alterações"));
  await screen.findByText("Bastiões por grupo");
  expect(mock).toHaveBeenCalledWith("prepare", {
    revision: "r",
    kind: "settings",
    payload: { jump_hosts: { LAB: "new-host", OLD: "backup" } },
  });
});
it("guides the first visit, remembers dismissal and allows replay without acting", async () => {
  localStorage.clear();
  const first = render(<App />);
  await screen.findByText("Saltar tour");
  fireEvent.click(screen.getByText("Seguinte"));
  expect(screen.getByText("2 de 4")).toBeTruthy();
  fireEvent.click(screen.getByText("Anterior"));
  fireEvent.click(screen.getByText("Saltar tour"));
  first.unmount();
  render(<App />);
  await screen.findByText("Cache");
  expect(screen.queryByText("Saltar tour")).toBeNull();
  fireEvent.click(screen.getByLabelText("Ajuda e tour"));
  fireEvent.click(screen.getByText("Tour guiado"));
  for (let i = 0; i < 3; i++) fireEvent.click(screen.getByText("Seguinte"));
  fireEvent.click(screen.getByText("Concluir"));
  expect(screen.queryByText("Saltar tour")).toBeNull();
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("selects visible services only and resets selection on search", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.keyDown(window, { ctrlKey: true, key: "k" });
  const input = screen.getByRole("searchbox");
  expect(document.activeElement).toBe(input);
  fireEvent.click(screen.getByLabelText("Selecionar DB LAB"));
  fireEvent.change(input, { target: { value: "Cache" } });
  expect(screen.queryByText("Ligar selecionados")).toBeNull();
  expect(screen.queryByText("Ligar inativos")).toBeNull();
  fireEvent.click(screen.getByLabelText("Selecionar visíveis"));
  fireEvent.click(screen.getByText("Ligar selecionados"));
  expect(screen.getByRole("button", { name: "Ligar 1 túnel" })).toBeTruthy();
  expect(screen.queryByText(/oculto/)).toBeNull();
});
it("protects external sessions and gives production context", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [
      { ...rows[0], external: true, state: "up" },
      { ...rows[1], group: "PRD" },
    ],
  });
  render(<App />);
  await screen.findByText("Cache");
  expect(screen.getByText("Externo")).toBeTruthy();
  expect(screen.queryByLabelText("Desligar DB LAB")).toBeNull();
  fireEvent.click(screen.getByLabelText("Ligar Cache PRD"));
  expect(screen.getByText(/produção/i)).toBeTruthy();
});
it("shows compact filters and edits from detail", async () => {
  const { container } = render(<App />);
  await screen.findByText("Cache");
  expect(container.querySelector(".card")).toBeNull();
  expect(screen.queryByText("Destino")).toBeNull();
  fireEvent.click(screen.getByText("DB"));
  expect(screen.getByText(/db.test:22/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Editar DB LAB"));
  expect(screen.getByText("Remover")).toBeTruthy();
});
it("cancels the unsent part of a batch", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: Array.from({ length: 6 }, (_, i) => ({
      ...rows[0],
      service: "db" + i,
    })),
  });
  render(<App />);
  await screen.findByText("db0");
  fireEvent.click(screen.getByLabelText("Selecionar visíveis"));
  fireEvent.click(screen.getByText("Ligar selecionados"));
  let finish!: (r: unknown) => void;
  mock.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Ligar 6 túneis" }));
  fireEvent.click(await screen.findByText("Cancelar restantes"));
  finish({
    ok: true,
    results: Array.from({ length: 4 }, (_, i) => ({
      ...rows[0],
      service: "db" + i,
      action: "started",
    })),
  });
  await screen.findByText(/db5.*Cancelado/);
  expect(mock.mock.calls.filter(([cmd]) => cmd === "operate")).toHaveLength(1);
});

it("checks application releases independently of the CSV", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Gestão"));
  mock.mockResolvedValueOnce({ ok: true, version: "1.10.0" });
  fireEvent.click(screen.getByText("Verificar versão"));
  await screen.findByText(/1.10.0 disponível/);
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot", "tools"]);
});
it("keeps earlier outcomes if a later batch loses its reply", async () => {
  const batch = Array.from({ length: 9 }, (_, i) => ({
    ...rows[0],
    service: "db" + i,
  }));
  mock.mockResolvedValue({ ...snapshot, rows: batch });
  render(<App />);
  await screen.findByText("db0");
  fireEvent.click(screen.getByLabelText("Selecionar visíveis"));
  fireEvent.click(screen.getByText("Ligar selecionados"));
  mock
    .mockResolvedValueOnce({
      ok: true,
      results: batch.slice(0, 4).map((r) => ({ ...r, action: "started" })),
    })
    .mockRejectedValueOnce("timeout");
  fireEvent.click(screen.getByRole("button", { name: "Ligar 9 túneis" }));
  await screen.findByText(/db0.*Arranque solicitado/);
  expect(screen.getByText(/db4.*Resultado por confirmar/)).toBeTruthy();
  expect(screen.getByText(/db8.*Cancelado/)).toBeTruthy();
  expect(screen.queryByText("Repetir falhas")).toBeNull();
  expect(mock.mock.calls.filter(([cmd]) => cmd === "operate")).toHaveLength(2);
});

it("explains an occupied port and previews a personal alternative before writing", async () => {
  const conflict = {
    ...rows[2],
    port_issue: "occupied",
    suggested_port: "4444",
  };
  mock.mockResolvedValue({ ...snapshot, rows: [conflict] });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Resolver API TST"));
  expect(screen.getByText(/porta 4402 já está em uso/i)).toBeTruthy();
  fireEvent.click(screen.getByText("Usar porta 4444"));
  expect((screen.getByLabelText("Porta local") as HTMLInputElement).value).toBe(
    "4444",
  );
  mock.mockResolvedValueOnce({
    ok: true,
    file: "demo.local.csv",
    token: "port",
    changes: ["Porta local de 4402 para 4444"],
  });
  fireEvent.click(screen.getByText("Rever alterações"));
  await screen.findByText("Porta local de 4402 para 4444");
  expect(mock).toHaveBeenCalledWith("prepare", {
    kind: "edit",
    revision: "r",
    payload: {
      scope: "local",
      target: { group: "TST", service: "API" },
      alternative: "4444",
    },
  });
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot", "prepare"]);
  fireEvent.click(screen.getByText("Cancelar"));
  expect(mock.mock.calls.some(([cmd]) => cmd === "commit")).toBe(false);
});
it("identifies which other service already uses this port", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [
      {
        ...rows[2],
        port_issue: "duplicate",
        port_peer: "LAB / Redis",
        suggested_port: "4444",
      },
    ],
  });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Resolver API TST"));
  expect(screen.getByText(/LAB \/ Redis/)).toBeTruthy();
});
it("does not offer to replace a matching external SSH process", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...rows[0], state: "up", external: true }],
  });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Detalhes DB LAB"));
  expect(screen.getByText(/já existe.*4400/i)).toBeTruthy();
  expect(screen.queryByText(/Usar porta/)).toBeNull();
  expect(mock).toHaveBeenCalledTimes(1);
});

it("shows three status cards scoped to the current environment and search", async () => {
  render(<App />);
  await screen.findByText("Cache");
  const cards = screen.getByRole("group", { name: "Resumo dos túneis" });
  const counts = () =>
    Array.from(cards.querySelectorAll("strong"), (n) => n.textContent);
  expect(cards.querySelectorAll("button")).toHaveLength(3);
  expect(counts()).toEqual(["0", "2", "1"]);
  expect(screen.getAllByText("Conflitos")).toHaveLength(1);
  fireEvent.click(screen.getByText("Conflitos"));
  expect(screen.queryByText("Cache")).toBeNull();
  expect(counts()).toEqual(["0", "2", "1"]);
  fireEvent.click(screen.getByText("Conflitos"));
  fireEvent.click(screen.getByTitle("LAB"));
  expect(counts()).toEqual(["0", "2", "0"]);
  fireEvent.change(
    screen.getByLabelText("Pesquisar por serviço, grupo ou porta"),
    { target: { value: "Cache" } },
  );
  expect(counts()).toEqual(["0", "1", "0"]);
});

it("toggles the glass decoration without losing the filtered list", async () => {
  const { container } = render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByText("Inativos"));
  expect(container.querySelectorAll(".status-card .liquid-wave")).toHaveLength(
    3,
  );
  fireEvent.click(screen.getByLabelText("Aparência"));
  fireEvent.click(screen.getByText("Liquid Glass"));
  expect(container.querySelector(".liquid-wave")).toBeNull();
  expect(
    screen
      .getByText("Inativos")
      .closest("button")
      ?.getAttribute("aria-pressed"),
  ).toBe("true");
  fireEvent.click(screen.getByText("Liquid Glass"));
  expect(container.querySelectorAll(".status-card .liquid-wave")).toHaveLength(
    3,
  );
});

it("offers midnight, blue and light themes without overwriting the profile", async () => {
  const { container } = render(<App />);
  await screen.findByText("Cache");
  const root = container.querySelector(".workspace")!;
  expect(root.classList.contains("midnight")).toBe(true);
  fireEvent.click(screen.getByLabelText("Aparência"));
  for (const [name, theme] of [
    ["Claro", "light"],
    ["Azul", "blue"],
    ["Meia-noite", "midnight"],
  ]) {
    const select = screen.getByRole("button", { name });
    fireEvent.click(select);
    expect(root.classList.contains(theme)).toBe(true);
    expect(select.getAttribute("aria-pressed")).toBe("true");
  }
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});

it("offers the SSH guide from the first tour without saving settings", async () => {
  localStorage.clear();
  render(<App />);
  fireEvent.click(await screen.findByText("Abrir guia rápido"));
  expect(screen.queryByText("Saltar tour")).toBeNull();
  fireEvent.click(screen.getByText("Configurar SSH"));
  expect(screen.getByText("ssh salto-lab")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
  mock.mockResolvedValueOnce({ ok: true, ssh_host: "", jump_hosts: {} });
  fireEvent.click(screen.getByText("Abrir configuração SSH"));
  expect(
    ((await screen.findByLabelText("Servidor SSH")) as HTMLInputElement).value,
  ).toBe("");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot", "tools"]);
});

it("keeps the active group and personal destination when starting a guided tunnel", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByTitle("LAB"));
  fireEvent.click(screen.getByLabelText("Ajuda e tour"));
  fireEvent.click(screen.getByText("Criar um túnel"));
  expect(screen.getByText("localhost:8080")).toBeTruthy();
  fireEvent.click(screen.getByText("Abrir novo túnel"));
  expect((screen.getByLabelText("Grupo") as HTMLInputElement).value).toBe(
    "LAB",
  );
  expect(
    (screen.getByLabelText("Ficheiro de destino") as HTMLSelectElement).value,
  ).toBe("local");
  const service = screen.getByLabelText("Serviço") as HTMLInputElement;
  fireEvent.change(service, { target: { value: "Rascunho" } });
  fireEvent.click(screen.getByText("Como preencher estes campos?"));
  expect(screen.getByText("localhost:8080")).toBeTruthy();
  expect(service.value).toBe("Rascunho");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot"]);
});

it("distinguishes selecting a CSV from replacing data with JSON", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Ajuda e tour"));
  fireEvent.click(screen.getByText("Importar um JSON"));
  expect(screen.getByText(/substitui todas as linhas/i)).toBeTruthy();
  fireEvent.click(screen.getByText("Abrir importação JSON"));
  expect(
    (screen.getByLabelText("Colar JSON") as HTMLTextAreaElement).value,
  ).toBe("");
  fireEvent.click(screen.getByText("Cancelar"));
  fireEvent.click(screen.getByLabelText("Ajuda e tour"));
  fireEvent.click(screen.getByText("Abrir um CSV"));
  expect(screen.getByText("LAB;API;8080;api.test;80")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Escolher ficheiro CSV"));
  await waitFor(() =>
    expect(mock).toHaveBeenCalledWith("select_source", { kind: "csv" }),
  );
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual([
    "snapshot",
    "select_source",
  ]);
});

it("keeps the help readable without a profile and offers setup", async () => {
  mock.mockResolvedValue({ ok: false, error: "missing" });
  render(<App />);
  await screen.findByText("Criar configuração");
  fireEvent.click(screen.getByLabelText("Ajuda e tour"));
  fireEvent.click(screen.getByText("Criar um túnel"));
  expect(screen.getByText("localhost:8080")).toBeTruthy();
  expect(screen.queryByText("Abrir novo túnel")).toBeNull();
  fireEvent.click(screen.getByText("Criar configuração vazia"));
  expect(screen.getByText("Criar CSV")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
});

it("labels both ends of a tunnel in plain language and uses a plug to connect", async () => {
  render(<App />);
  fireEvent.click(await screen.findByText("DB"));
  expect(screen.getByText("Endereço local")).toBeTruthy();
  expect(screen.getByText("Destino remoto")).toBeTruthy();
  expect(screen.getByText("127.0.0.1:4400")).toBeTruthy();
  expect(screen.getByText("db.test:22")).toBeTruthy();
  fireEvent.click(screen.getByText("Cancelar"));
  expect(
    screen.getByLabelText("Ligar DB LAB").querySelector("svg.lucide-plug"),
  ).toBeTruthy();
});

it("can clear the first selection without starting a tunnel", async () => {
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Selecionar visíveis"));
  expect(screen.getByText("Ligar selecionados")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Limpar seleção" }));
  expect(screen.queryByText("Ligar selecionados")).toBeNull();
  expect(mock).toHaveBeenCalledTimes(1);
});

const connected = { ...rows[0], state: "up", instance: "test-session" };
it("offers addresses for inactive and confirmed active services and copies host and port by default", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  mock.mockResolvedValue({
    ...snapshot,
    rows: [
      connected,
      rows[1],
      rows[2],
      ...[
        { external: true },
        { starting: true },
        { unverified: true },
        { reconnecting: true },
      ].map((flags, i) => ({ ...connected, service: "test" + i, ...flags })),
    ],
  });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Endereço de DB LAB"));
  expect(screen.getAllByLabelText(/^Endereço de /)).toHaveLength(2);
  expect(screen.queryByText("Abrir no navegador")).toBeNull();
  expect(screen.getByText("127.0.0.1:4400")).toBeTruthy();
  fireEvent.click(screen.getByText("Copiar endereço"));
  await screen.findByText("Endereço copiado");
  expect(writeText).toHaveBeenCalledWith("127.0.0.1:4400");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot"]);
  Reflect.deleteProperty(navigator, "clipboard");
});

it("previews a local URL with a path and only opens it on explicit request", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [
      connected,
      { ...connected, service: "Cache", local_port: "4401", instance: "other" },
    ],
  });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Endereço de DB LAB"));
  fireEvent.click(screen.getByText("HTTPS"));
  const path = screen.getByLabelText("Caminho");
  fireEvent.change(path, { target: { value: "//external.test" } });
  expect(
    (
      screen
        .getByText("Abrir no navegador")
        .closest("button") as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  expect(
    (screen.getByText("Copiar URL").closest("button") as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(path, { target: { value: "/index.html" } });
  expect(screen.getByText("https://127.0.0.1:4400/index.html")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
  mock.mockResolvedValueOnce({ ok: true });
  fireEvent.click(screen.getByText("Abrir no navegador"));
  await screen.findByText("Pedido enviado ao navegador");
  expect(mock).toHaveBeenCalledWith("open_tunnel", {
    revision: "r",
    target: { group: "LAB", service: "DB" },
    instance: "test-session",
    scheme: "https",
    path: "/index.html",
  });
  fireEvent.click(screen.getByText("Fechar"));
  fireEvent.click(screen.getByLabelText("Endereço de DB LAB"));
  expect(screen.getByText("https://127.0.0.1:4400/index.html")).toBeTruthy();
  fireEvent.click(screen.getByText("Fechar"));
  fireEvent.click(screen.getByLabelText("Endereço de Cache LAB"));
  expect(screen.queryByText("Abrir no navegador")).toBeNull();
  expect(mock).toHaveBeenCalledTimes(2);
});

it("disables local URLs if the tunnel is replaced while viewing the address", async () => {
  mock.mockResolvedValue({ ...snapshot, rows: [connected] });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Endereço de DB LAB"));
  fireEvent.click(screen.getByText("HTTP"));
  expect(screen.getByText("http://127.0.0.1:4400/")).toBeTruthy();
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...connected, instance: "changed" }],
  });
  fireEvent(window, new Event("focus"));
  await screen.findByText(/ligação mudou/i);
  expect(screen.queryByText("Abrir no navegador")).toBeNull();
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});

it("tracks starts and stops in assisted mode without a manual refresh", async () => {
  const assisted = {
    ...snapshot,
    assisted: true,
    settings: { refresh_interval: 60, has_host: true },
  };
  mock.mockResolvedValue(assisted);
  vi.useFakeTimers();
  try {
    const { act } = await import("@testing-library/react");
    await act(async () => {
      render(<App />);
    });
    expect(screen.getByText("Modo assistido")).toBeTruthy();
    expect(screen.getByLabelText("Ligar DB LAB")).toBeTruthy();
    mock.mockResolvedValue({
      ...assisted,
      rows: [connected, rows[1], rows[2]],
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByLabelText("Desligar DB LAB")).toBeTruthy();
    mock.mockResolvedValue(assisted);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByLabelText("Ligar DB LAB")).toBeTruthy();
    expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual([
      "snapshot",
      "snapshot",
      "snapshot",
    ]);
  } finally {
    vi.useRealTimers();
  }
});

it("copies the local HTTP URL or just the port without opening or starting a service", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  mock.mockResolvedValue({
    ...snapshot,
    rows: [
      connected,
      rows[1],
      rows[2],
      { ...rows[1], service: "Bad", local_port: "4401/path" },
      { ...rows[1], service: "Overflow", local_port: "65536" },
      { ...connected, service: "External", local_port: "4403", external: true },
    ],
  });
  try {
    render(<App />);
    fireEvent.click(
      await screen.findByLabelText("Copiar URL http://localhost:4401"),
    );
    await screen.findByText("URL copiada. http://localhost:4401");
    fireEvent.click(screen.getByLabelText("Copiar porta 4400"));
    await screen.findByText("Porta 4400 copiada");
    fireEvent.click(screen.getByLabelText("Copiar URL http://localhost:4400"));
    await screen.findByText("URL copiada. http://localhost:4400");
    expect(screen.getAllByLabelText(/^Copiar URL http/)).toHaveLength(2);
    expect(writeText.mock.calls).toEqual([
      ["http://localhost:4401"],
      ["4400"],
      ["http://localhost:4400"],
    ]);
    expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot"]);
  } finally {
    Reflect.deleteProperty(navigator, "clipboard");
  }
});

it("offers format selection for a stopped service and never opens or connects it", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  try {
    render(<App />);
    fireEvent.click(await screen.findByLabelText("Endereço de Cache LAB"));
    expect(screen.getByText(/Túnel inativo/)).toBeTruthy();
    fireEvent.click(screen.getByText("HTTP"));
    fireEvent.change(screen.getByLabelText("Caminho"), {
      target: { value: "/index.html" },
    });
    expect(screen.queryByText("Abrir no navegador")).toBeNull();
    fireEvent.click(screen.getByText("Copiar URL"));
    await screen.findByText("URL copiada");
    expect(writeText).toHaveBeenCalledWith("http://127.0.0.1:4401/index.html");
    expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot"]);
    expect(screen.queryByLabelText("Endereço de API TST")).toBeNull();
  } finally {
    Reflect.deleteProperty(navigator, "clipboard");
  }
});

it("offers detected aliases and opt-in agent use for review", async () => {
  render(<App />);
  await screen.findByText("Cache");
  mock.mockResolvedValueOnce({
    ok: true,
    ssh_host: "",
    jump_hosts: {},
    aliases: ["lab"],
    ssh_agent: false,
    agent_status: "ready",
  });
  fireEvent.keyDown(window, { ctrlKey: true, key: "," });
  fireEvent.click(await screen.findByText("Usar lab"));
  expect(
    (screen.getByLabelText("Servidor SSH") as HTMLInputElement).value,
  ).toBe("lab");
  fireEvent.click(screen.getByLabelText("Usar agente SSH"));
  mock.mockResolvedValueOnce({ ok: true, changes: ["Agente SSH"], token: "t" });
  fireEvent.click(screen.getByText("Rever alterações"));
  expect(mock.mock.calls.at(-1)?.[1]).toMatchObject({
    payload: { ssh_host: "lab", ssh_agent: true },
  });
});

it.each([true, false])(
  "reviews a catalogue file and only commits additions (%s)",
  async (fresh) => {
    render(<App />);
    await screen.findByText("Cache");
    fireEvent.click(screen.getByLabelText("Gestão"));
    const file = new File(["LAB;api;8080;api.test;80"], "demo.csv");
    mock.mockResolvedValueOnce({
      ok: true,
      file: "demo.local.csv",
      token: fresh ? "one" : null,
      changes: fresh ? ["Adicionar LAB / api"] : [],
      preserved: 3,
      existing: 1,
      conflicts: ["LAB / other · porta ocupada"],
    });
    fireEvent.change(screen.getByLabelText("Ficheiro de atualização"), {
      target: { files: [file] },
    });
    await screen.findByText("LAB / other · porta ocupada");
    expect(mock.mock.calls.at(-1)).toMatchObject([
      "prepare",
      {
        kind: "merge",
        revision: "r",
        payload: { content: expect.any(String) },
      },
    ]);
    expect(mock.mock.calls.some(([k]) => k === "commit")).toBe(false);
    if (!fresh) {
      expect(screen.queryByText("Aplicar atualização")).toBeNull();
      return;
    }
    mock.mockResolvedValueOnce(snapshot);
    fireEvent.click(
      screen.getByRole("button", { name: "Aplicar atualização" }),
    );
    await waitFor(() =>
      expect(mock).toHaveBeenCalledWith("commit", { token: "one" }),
    );
  },
);
