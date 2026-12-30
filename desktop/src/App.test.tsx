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
  const field = await screen.findByLabelText("SSH server");
  fireEvent.change(field, { target: { value: "ssh ana@lab.test" } });
  expect(
    (screen.getByText("Review changes") as HTMLButtonElement).disabled,
  ).toBe(true);
  fireEvent.click(screen.getByText("Use ana@lab.test"));
  expect((field as HTMLInputElement).value).toBe("ana@lab.test");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot", "tools"]);
});
it("guides the creation of a first service in an empty CSV", async () => {
  localStorage.clear();
  mock.mockResolvedValue({ ...snapshot, rows: [] });
  render(<App />);
  await screen.findByText("Skip tour");
  expect(screen.getByText("Add a service")).toBeTruthy();
  expect(screen.queryByText("Filter by status")).toBeNull();
});
it("includes pending reconnections in Stop all", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...rows[0], reconnecting: true }],
  });
  render(<App />);
  await screen.findByText("DB");
  fireEvent.click(screen.getByText("Stop all"));
  expect(screen.getByRole("button", { name: "Disconnect 1 tunnel" })).toBeTruthy();
});
it("loads and previews the selected CSV layer", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Management"));
  mock.mockResolvedValueOnce({ ok: true, text: "LAB;DB;1234;db.test;22" });
  fireEvent.click(screen.getByText("Edit CSV"));
  const field = await screen.findByDisplayValue("LAB;DB;1234;db.test;22");
  fireEvent.change(field, { target: { value: "LAB;DB;5555;db.test;22" } });
  mock.mockResolvedValueOnce({
    ok: true,
    token: "one",
    file: "demo.csv",
    changes: ["Alterar LAB / DB"],
  });
  fireEvent.click(screen.getByText("Review changes"));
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
  fireEvent.click(screen.getByLabelText("Management"));
  expect(screen.getByText("Edit CSV")).toBeTruthy();
  fireEvent.click(screen.getByText("Reload and restart"));
  expect(
    await screen.findByRole("button", { name: "Restart 1 tunnel" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByText("Cancel"));
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("refreshes explicitly and selects individual services", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByRole("button", { name: "Reload" }));
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByLabelText("Select DB LAB"));
  fireEvent.click(screen.getByText("Connect selected"));
  expect(screen.getByRole("button", { name: "Connect 1 tunnel" })).toBeTruthy();
  fireEvent.click(screen.getByText("Cancel"));
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("previews a removal before the explicit write", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByText("DB"));
  fireEvent.click(screen.getByLabelText("Edit DB LAB"));
  mock.mockResolvedValueOnce({
    ok: true,
    token: "test",
    file: "demo.csv",
    changes: ["Remove LAB / DB"],
  });
  fireEvent.click(screen.getByText("Remove"));
  await screen.findByText("Remove LAB / DB");
  expect(mock.mock.calls.some(([cmd]) => cmd === "commit")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Confirm changes" }));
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
  fireEvent.click(screen.getByText("Stop all"));
  expect(
    screen.getByRole("button", { name: "Disconnect 3 tunnels" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByText("Cancel"));
  fireEvent.click(screen.getByLabelText("Management"));
  for (const name of [
    "New tunnel",
    "Import JSON",
    "Sync CSV",
    "SSH settings",
    "Restore backup",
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
  fireEvent.click(screen.getByLabelText("Select visible rows"));
  fireEvent.click(screen.getByText("Connect selected"));
  mock.mockResolvedValueOnce({
    ok: true,
    results: [
      { ...rows[0], action: "started" },
      { ...rows[1], action: "failed", reason: "ssh" },
    ],
  });
  fireEvent.click(screen.getByRole("button", { name: "Connect 2 tunnels" }));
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
  expect(await screen.findByText("Retry failed")).toBeTruthy();
});
it("offers recovery on failure and never retries a mutation", async () => {
  mock.mockRejectedValueOnce("offline");
  render(<App />);
  fireEvent.click(await screen.findByText("Retry"));
  await screen.findByText("Cache");
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("distinguishes an empty file from an empty search and locks conflicts", async () => {
  render(<App />);
  await screen.findByText("Cache");
  expect(screen.queryByLabelText("Disconnect API TST")).toBeNull();
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "absent" },
  });
  expect(screen.getByText("No results")).toBeTruthy();
  fireEvent.click(screen.getByText("Clear filters"));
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
  fireEvent.click(screen.getByLabelText("Choose source"));
  fireEvent.click(screen.getByText("Choose CSV"));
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
  fireEvent.click(await screen.findByLabelText("Disconnect DB LAB"));
  mock.mockResolvedValueOnce({
    ...snapshot,
    rows: [{ ...active, instance: "second" }],
  });
  fireEvent(window, new Event("focus"));
  await screen.findByText(/Selection changed/);
  expect(
    (
      screen.getByRole("button", {
        name: "Disconnect 1 tunnel",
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
  fireEvent.click(screen.getByLabelText("Appearance"));
  expect(
    (screen.getByLabelText("Resume animations") as HTMLButtonElement).disabled,
  ).toBe(true);
  fireEvent.click(screen.getByText("Liquid Glass"));
  fireEvent.click(screen.getByRole("button", { name: "Light" }));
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
  expect(screen.queryByText(/^Active tunnels/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Active\s*\d/ }));
  expect(screen.queryByText("Cache")).toBeNull();
  expect(screen.getByLabelText("Disconnect DB LAB")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Show all statuses"));
  expect(screen.getByText("Cache")).toBeTruthy();
  expect(screen.queryByLabelText("Status")).toBeNull();
});
it("explains SSH and edits hosts by group without losing other assignments", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Management"));
  expect(screen.getByText(/Keep connections open/)).toBeTruthy();
  expect(screen.queryByText("Reload and restart")).toBeNull();
  mock.mockResolvedValueOnce({
    ok: true,
    ssh_host: "myhost",
    jump_hosts: { OLD: "backup" },
  });
  fireEvent.click(screen.getByText("SSH settings"));
  await screen.findByText(/user@server/);
  expect(screen.queryByText(/by group in JSON/)).toBeNull();
  fireEvent.click(screen.getByText("Servers by group"));
  fireEvent.change(screen.getByLabelText("Server for LAB"), {
    target: { value: "new-host" },
  });
  mock.mockResolvedValueOnce({
    ok: true,
    token: "one",
    file: "app_config.json",
    changes: ["Bastions by group"],
  });
  fireEvent.click(screen.getByText("Review changes"));
  await screen.findByText("Bastions by group");
  expect(mock).toHaveBeenCalledWith("prepare", {
    revision: "r",
    kind: "settings",
    payload: { jump_hosts: { LAB: "new-host", OLD: "backup" } },
  });
});
it("guides the first visit, remembers dismissal and allows replay without acting", async () => {
  localStorage.clear();
  const first = render(<App />);
  await screen.findByText("Skip tour");
  fireEvent.click(screen.getByText("Next"));
  expect(screen.getByText("2 of 4")).toBeTruthy();
  fireEvent.click(screen.getByText("Previous"));
  fireEvent.click(screen.getByText("Skip tour"));
  first.unmount();
  render(<App />);
  await screen.findByText("Cache");
  expect(screen.queryByText("Skip tour")).toBeNull();
  fireEvent.click(screen.getByLabelText("Help and tour"));
  fireEvent.click(screen.getByText("Guided tour"));
  for (let i = 0; i < 3; i++) fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Finish"));
  expect(screen.queryByText("Skip tour")).toBeNull();
  expect(mock.mock.calls.every(([cmd]) => cmd === "snapshot")).toBe(true);
});
it("selects visible services only and resets selection on search", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.keyDown(window, { ctrlKey: true, key: "k" });
  const input = screen.getByRole("searchbox");
  expect(document.activeElement).toBe(input);
  fireEvent.click(screen.getByLabelText("Select DB LAB"));
  fireEvent.change(input, { target: { value: "Cache" } });
  expect(screen.queryByText("Connect selected")).toBeNull();
  expect(screen.queryByText("Connect inactive")).toBeNull();
  fireEvent.click(screen.getByLabelText("Select visible rows"));
  fireEvent.click(screen.getByText("Connect selected"));
  expect(screen.getByRole("button", { name: "Connect 1 tunnel" })).toBeTruthy();
  expect(screen.queryByText(/hidden/)).toBeNull();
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
  expect(screen.getAllByText("External")[0]).toBeTruthy();
  expect(screen.queryByLabelText("Disconnect DB LAB")).toBeNull();
  fireEvent.click(screen.getByLabelText("Connect Cache PRD"));
  expect(screen.getByText(/production/i)).toBeTruthy();
});
it("shows compact filters and edits from detail", async () => {
  const { container } = render(<App />);
  await screen.findByText("Cache");
  expect(container.querySelector(".card")).toBeNull();
  expect(screen.queryByText("Destino")).toBeNull();
  fireEvent.click(screen.getByText("DB"));
  expect(screen.getByText(/db.test:22/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Edit DB LAB"));
  expect(screen.getByText("Remove")).toBeTruthy();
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
  fireEvent.click(screen.getByLabelText("Select visible rows"));
  fireEvent.click(screen.getByText("Connect selected"));
  let finish!: (r: unknown) => void;
  mock.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Connect 6 tunnels" }));
  fireEvent.click(await screen.findByText("Cancel remaining"));
  finish({
    ok: true,
    results: Array.from({ length: 4 }, (_, i) => ({
      ...rows[0],
      service: "db" + i,
      action: "started",
    })),
  });
  await screen.findByText(/db5.*Canceled/);
  expect(mock.mock.calls.filter(([cmd]) => cmd === "operate")).toHaveLength(1);
});

it("checks application releases independently of the CSV", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Management"));
  mock.mockResolvedValueOnce({ ok: true, version: "1.10.0" });
  fireEvent.click(screen.getByText("Check version"));
  await screen.findByText(/1.10.0 available/);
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
  fireEvent.click(screen.getByLabelText("Select visible rows"));
  fireEvent.click(screen.getByText("Connect selected"));
  mock
    .mockResolvedValueOnce({
      ok: true,
      results: batch.slice(0, 4).map((r) => ({ ...r, action: "started" })),
    })
    .mockRejectedValueOnce("timeout");
  fireEvent.click(screen.getByRole("button", { name: "Connect 9 tunnels" }));
  await screen.findByText(/db0.*Start requested/);
  expect(screen.getByText(/db4.*Result unconfirmed/)).toBeTruthy();
  expect(screen.getByText(/db8.*Canceled/)).toBeTruthy();
  expect(screen.queryByText("Retry failed")).toBeNull();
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
  fireEvent.click(await screen.findByLabelText("Resolve API TST"));
  expect(screen.getByText(/port 4402 is in use/i)).toBeTruthy();
  fireEvent.click(screen.getByText("Use port 4444"));
  expect((screen.getByLabelText("Local port") as HTMLInputElement).value).toBe(
    "4444",
  );
  mock.mockResolvedValueOnce({
    ok: true,
    file: "demo.local.csv",
    token: "port",
    changes: ["Local port from 4402 to 4444"],
  });
  fireEvent.click(screen.getByText("Review changes"));
  await screen.findByText("Local port from 4402 to 4444");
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
  fireEvent.click(screen.getByText("Cancel"));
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
  fireEvent.click(await screen.findByLabelText("Resolve API TST"));
  expect(screen.getByText(/LAB \/ Redis/)).toBeTruthy();
});
it("does not offer to replace a matching external SSH process", async () => {
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...rows[0], state: "up", external: true }],
  });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Details DB LAB"));
  expect(screen.getByText(/already exists.*4400/i)).toBeTruthy();
  expect(screen.queryByText(/Use port/)).toBeNull();
  expect(mock).toHaveBeenCalledTimes(1);
});

it("shows three status cards scoped to the current environment and search", async () => {
  render(<App />);
  await screen.findByText("Cache");
  const cards = screen.getByRole("group", { name: "Tunnel overview" });
  const counts = () =>
    Array.from(cards.querySelectorAll("strong"), (n) => n.textContent);
  expect(cards.querySelectorAll("button")).toHaveLength(3);
  expect(counts()).toEqual(["0", "2", "1"]);
  expect(screen.getAllByText("Conflicts")).toHaveLength(1);
  fireEvent.click(screen.getByText("Conflicts"));
  expect(screen.queryByText("Cache")).toBeNull();
  expect(counts()).toEqual(["0", "2", "1"]);
  fireEvent.click(screen.getByText("Conflicts"));
  fireEvent.click(screen.getByTitle("LAB"));
  expect(counts()).toEqual(["0", "2", "0"]);
  fireEvent.change(
    screen.getByLabelText("Search by service, group or port"),
    { target: { value: "Cache" } },
  );
  expect(counts()).toEqual(["0", "1", "0"]);
});

it("toggles the glass decoration without losing the filtered list", async () => {
  const { container } = render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByRole("button", { name: /^Inactive\s*\d/ }));
  expect(container.querySelectorAll(".status-card .liquid-wave")).toHaveLength(
    3,
  );
  fireEvent.click(screen.getByLabelText("Appearance"));
  fireEvent.click(screen.getByText("Liquid Glass"));
  expect(container.querySelector(".liquid-wave")).toBeNull();
  expect(
    screen
      .getByRole("button", { name: /^Inactive\s*\d/ })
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
  fireEvent.click(screen.getByLabelText("Appearance"));
  for (const [name, theme] of [
    ["Light", "light"],
    ["Blue", "blue"],
    ["Midnight", "midnight"],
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
  fireEvent.click(await screen.findByText("Open quick guide"));
  expect(screen.queryByText("Skip tour")).toBeNull();
  fireEvent.click(screen.getByText("Set up SSH"));
  expect(screen.getByText("ssh lab-jump")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
  mock.mockResolvedValueOnce({ ok: true, ssh_host: "", jump_hosts: {} });
  fireEvent.click(screen.getByText("Open SSH settings"));
  expect(
    ((await screen.findByLabelText("SSH server")) as HTMLInputElement).value,
  ).toBe("");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot", "tools"]);
});

it("keeps the active group and personal destination when starting a guided tunnel", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByTitle("LAB"));
  fireEvent.click(screen.getByLabelText("Help and tour"));
  fireEvent.click(screen.getByText("Create a tunnel"));
  expect(screen.getByText("localhost:8080")).toBeTruthy();
  fireEvent.click(screen.getByText("Open new tunnel"));
  expect((screen.getByLabelText("Group") as HTMLInputElement).value).toBe(
    "LAB",
  );
  expect(
    (screen.getByLabelText("Destination file") as HTMLSelectElement).value,
  ).toBe("local");
  const service = screen.getByLabelText("Service") as HTMLInputElement;
  fireEvent.change(service, { target: { value: "Rascunho" } });
  fireEvent.click(screen.getByText("How do I fill in these fields?"));
  expect(screen.getByText("localhost:8080")).toBeTruthy();
  expect(service.value).toBe("Rascunho");
  expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot"]);
});

it("distinguishes selecting a CSV from replacing data with JSON", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Help and tour"));
  fireEvent.click(screen.getByText("Import JSON data"));
  expect(screen.getByText(/replaces all rows/i)).toBeTruthy();
  fireEvent.click(screen.getByText("Open JSON import"));
  expect(
    (screen.getByLabelText("Paste JSON") as HTMLTextAreaElement).value,
  ).toBe("");
  fireEvent.click(screen.getByText("Cancel"));
  fireEvent.click(screen.getByLabelText("Help and tour"));
  fireEvent.click(screen.getByText("Open a CSV"));
  expect(screen.getByText("LAB;API;8080;api.test;80")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Choose CSV file"));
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
  await screen.findByText("Create configuration");
  fireEvent.click(screen.getByLabelText("Help and tour"));
  fireEvent.click(screen.getByText("Create a tunnel"));
  expect(screen.getByText("localhost:8080")).toBeTruthy();
  expect(screen.queryByText("Open new tunnel")).toBeNull();
  fireEvent.click(screen.getByText("Create empty configuration"));
  expect(screen.getByText("Create CSV")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
});

it("labels both ends of a tunnel in plain language and uses a plug to connect", async () => {
  render(<App />);
  fireEvent.click(await screen.findByText("DB"));
  expect(screen.getByText("Local address")).toBeTruthy();
  expect(screen.getByText("Remote destination")).toBeTruthy();
  expect(screen.getByText("127.0.0.1:4400")).toBeTruthy();
  expect(screen.getByText("db.test:22")).toBeTruthy();
  fireEvent.click(screen.getByText("Cancel"));
  expect(
    screen.getByLabelText("Connect DB LAB").querySelector("svg.lucide-plug"),
  ).toBeTruthy();
});

it("can clear the first selection without starting a tunnel", async () => {
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Select visible rows"));
  expect(screen.getByText("Connect selected")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
  expect(screen.queryByText("Connect selected")).toBeNull();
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
  fireEvent.click(await screen.findByLabelText("Address for DB LAB"));
  expect(screen.getAllByLabelText(/^Address for /)).toHaveLength(2);
  expect(screen.queryByText("Open in browser")).toBeNull();
  expect(screen.getByText("127.0.0.1:4400")).toBeTruthy();
  fireEvent.click(screen.getByText("Copy address"));
  await screen.findByText("Address copied");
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
  fireEvent.click(await screen.findByLabelText("Address for DB LAB"));
  fireEvent.click(screen.getByText("HTTPS"));
  const path = screen.getByLabelText("Path");
  fireEvent.change(path, { target: { value: "//external.test" } });
  expect(
    (
      screen
        .getByText("Open in browser")
        .closest("button") as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  expect(
    (screen.getByText("Copy URL").closest("button") as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(path, { target: { value: "/index.html" } });
  expect(screen.getByText("https://127.0.0.1:4400/index.html")).toBeTruthy();
  expect(mock).toHaveBeenCalledTimes(1);
  mock.mockResolvedValueOnce({ ok: true });
  fireEvent.click(screen.getByText("Open in browser"));
  await screen.findByText("Sent to browser");
  expect(mock).toHaveBeenCalledWith("open_tunnel", {
    revision: "r",
    target: { group: "LAB", service: "DB" },
    instance: "test-session",
    scheme: "https",
    path: "/index.html",
  });
  fireEvent.click(screen.getByText("Close"));
  fireEvent.click(screen.getByLabelText("Address for DB LAB"));
  expect(screen.getByText("https://127.0.0.1:4400/index.html")).toBeTruthy();
  fireEvent.click(screen.getByText("Close"));
  fireEvent.click(screen.getByLabelText("Address for Cache LAB"));
  expect(screen.queryByText("Open in browser")).toBeNull();
  expect(mock).toHaveBeenCalledTimes(2);
});

it("disables local URLs if the tunnel is replaced while viewing the address", async () => {
  mock.mockResolvedValue({ ...snapshot, rows: [connected] });
  render(<App />);
  fireEvent.click(await screen.findByLabelText("Address for DB LAB"));
  fireEvent.click(screen.getByText("HTTP"));
  expect(screen.getByText("http://127.0.0.1:4400/")).toBeTruthy();
  mock.mockResolvedValue({
    ...snapshot,
    rows: [{ ...connected, instance: "changed" }],
  });
  fireEvent(window, new Event("focus"));
  await screen.findByText(/connection changed/i);
  expect(screen.queryByText("Open in browser")).toBeNull();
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
    expect(screen.getByText("Assisted mode")).toBeTruthy();
    expect(screen.getByLabelText("Connect DB LAB")).toBeTruthy();
    mock.mockResolvedValue({
      ...assisted,
      rows: [connected, rows[1], rows[2]],
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByLabelText("Disconnect DB LAB")).toBeTruthy();
    mock.mockResolvedValue(assisted);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByLabelText("Connect DB LAB")).toBeTruthy();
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
      await screen.findByLabelText("Copy URL http://localhost:4401"),
    );
    await screen.findByText("URL copied. http://localhost:4401");
    fireEvent.click(screen.getByLabelText("Copy port 4400"));
    await screen.findByText("Port 4400 copied");
    fireEvent.click(screen.getByLabelText("Copy URL http://localhost:4400"));
    await screen.findByText("URL copied. http://localhost:4400");
    expect(screen.getAllByLabelText(/^Copy URL http/)).toHaveLength(2);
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
    fireEvent.click(await screen.findByLabelText("Address for Cache LAB"));
    expect(screen.getByText(/Tunnel inactive/)).toBeTruthy();
    fireEvent.click(screen.getByText("HTTP"));
    fireEvent.change(screen.getByLabelText("Path"), {
      target: { value: "/index.html" },
    });
    expect(screen.queryByText("Open in browser")).toBeNull();
    fireEvent.click(screen.getByText("Copy URL"));
    await screen.findByText("URL copied");
    expect(writeText).toHaveBeenCalledWith("http://127.0.0.1:4401/index.html");
    expect(mock.mock.calls.map(([cmd]) => cmd)).toEqual(["snapshot"]);
    expect(screen.queryByLabelText("Address for API TST")).toBeNull();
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
  fireEvent.click(await screen.findByText("Use lab"));
  expect(
    (screen.getByLabelText("SSH server") as HTMLInputElement).value,
  ).toBe("lab");
  fireEvent.click(screen.getByLabelText("Use SSH agent"));
  mock.mockResolvedValueOnce({ ok: true, changes: ["Agente SSH"], token: "t" });
  fireEvent.click(screen.getByText("Review changes"));
  expect(mock.mock.calls.at(-1)?.[1]).toMatchObject({
    payload: { ssh_host: "lab", ssh_agent: true },
  });
});

it.each([true, false])(
  "reviews a catalogue file and only commits additions (%s)",
  async (fresh) => {
    render(<App />);
    await screen.findByText("Cache");
    fireEvent.click(screen.getByLabelText("Management"));
    const file = new File(["LAB;api;8080;api.test;80"], "demo.csv");
    mock.mockResolvedValueOnce({
      ok: true,
      file: "demo.local.csv",
      token: fresh ? "one" : null,
      changes: fresh ? ["Add LAB / api"] : [],
      preserved: 3,
      existing: 1,
      conflicts: ["LAB / other · porta ocupada"],
    });
    fireEvent.change(screen.getByLabelText("Update file"), {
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
      expect(screen.queryByText("Apply update")).toBeNull();
      return;
    }
    mock.mockResolvedValueOnce(snapshot);
    fireEvent.click(
      screen.getByRole("button", { name: "Apply update" }),
    );
    await waitFor(() =>
      expect(mock).toHaveBeenCalledWith("commit", { token: "one" }),
    );
  },
);

it("reviews MCP permissions independently by environment", async () => {
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Management"));
  fireEvent.click(screen.getByText("MCP permissions"));
  fireEvent.change(screen.getByLabelText("LAB"), { target: { value: "operate" } });
  fireEvent.change(screen.getByLabelText("TST"), { target: { value: "off" } });
  mock.mockResolvedValueOnce({ ok: true, token: "m", changes: ["MCP permissions"] });
  fireEvent.click(screen.getByText("Review changes"));
  expect(mock.mock.calls.at(-1)?.[1]).toMatchObject({
    kind: "settings", payload: { mcp_access: { LAB: "operate", TST: "off" } },
  });
});

it("switches language live, preserves services and restores a manual choice", async () => {
  const view = render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Appearance"));
  fireEvent.change(screen.getByLabelText("Language"), { target: { value: "pt-BR" } });
  expect(screen.getByText("Túneis")).toBeTruthy();
  expect(screen.getByText("Cache")).toBeTruthy();
  expect(document.documentElement.lang).toBe("pt-BR");
  view.unmount();
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Aparência"));
  fireEvent.change(screen.getByLabelText("Idioma"), { target: { value: "pt-PT" } });
  expect(screen.getByText("Gestão")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Idioma"), { target: { value: "es-ES" } });
  expect(screen.getByText("Túneles")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Idioma"), { target: { value: "auto" } });
  expect(screen.getByText("Tunnels")).toBeTruthy();
});

it("offers explicit URL protection in advanced SSH settings", async () => {
  render(<App />);
  await screen.findByText("Cache");
  mock.mockResolvedValueOnce({ ok: true, ssh_host: "", jump_hosts: {} });
  fireEvent.keyDown(window, { ctrlKey: true, key: "," });
  const control = await screen.findByLabelText("Protect saved URLs in the system keychain");
  fireEvent.click(control);
  mock.mockResolvedValueOnce({ok: true, file: "app_config.json", changes: ["Protect saved URLs"], token: "review"});
  fireEvent.click(screen.getByText("Review changes"));
  await waitFor(() => expect(mock).toHaveBeenCalledWith("prepare", expect.objectContaining({
    payload: expect.objectContaining({protect_urls: true}),
  })));
});

it("shows machine ceilings without rewriting the saved preference", async () => {
  mock.mockResolvedValue({ ...snapshot, settings: { mcp_limits: { LAB: "read" }, mcp_access: {LAB: "manage"} } });
  render(<App />);
  await screen.findByText("Cache");
  fireEvent.click(screen.getByLabelText("Management"));
  fireEvent.click(screen.getByText("MCP permissions"));
  expect(screen.getByText(/Organization limit/)).toBeTruthy();
  expect((screen.getByLabelText("LAB") as HTMLSelectElement).value).toBe("manage");
});

it("can cancel URL protection while reviewing other settings", async () => {
  render(<App />);
  await screen.findByText("Cache");
  mock.mockResolvedValueOnce({ ok: true, ssh_host: "", jump_hosts: {} });
  fireEvent.keyDown(window, { ctrlKey: true, key: "," });
  const control = await screen.findByLabelText("Protect saved URLs in the system keychain");
  fireEvent.click(control);
  fireEvent.click(control);
  fireEvent.change(screen.getByLabelText("SSH server"), {target: {value: "test.example"}});
  mock.mockResolvedValueOnce({ok: true, file: "app_config.json", changes:["SSH server"], token:"review"});
  fireEvent.click(screen.getByText("Review changes"));
  expect(mock.mock.calls.at(-1)?.[1]).not.toHaveProperty("payload.protect_urls");
});
