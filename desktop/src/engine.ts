import { invoke } from "@tauri-apps/api/core";
import { localRequest } from "./local";

export type Status = "up" | "down" | "conflict" | "invalid" | "unknown";
export type Operation = "up" | "down" | "check" | "restart";
export type Target = { group: string; service: string };
export type Tunnel = Target & {
  state: Status;
  local_port: string;
  remote_ip: string;
  remote_port: string;
  origin: "local" | "shared";
  instance?: string;
  reconnecting?: boolean;
  external?: boolean;
  port_issue?: "occupied" | "duplicate" | "ssh";
  port_peer?: string;
  suggested_port?: string;
  starting?: boolean;
  unverified?: boolean;
};
export function confirmedTunnel(row: Tunnel) {
  return (
    row.state === "up" &&
    !!row.instance &&
    !row.starting &&
    !row.reconnecting &&
    !row.unverified &&
    !row.external
  );
}

export function canCopyAddress(row: Tunnel) {
  return (
    /^[1-9]\d{0,4}$/.test(row.local_port) &&
    Number(row.local_port) <= 65535 &&
    (confirmedTunnel(row) ||
      (row.state === "down" &&
        !row.starting &&
        !row.reconnecting &&
        !row.external &&
        !row.unverified &&
        !row.port_issue))
  );
}

export type Snapshot = {
  assisted?: boolean;
  settings?: {
    mcp_limits?: Record<string, "off" | "diagnostic" | "read" | "operate" | "manage">;
    mcp_access?: Record<string, "off" | "diagnostic" | "read" | "operate" | "manage">;
    mcp_configured?: boolean;
    has_host: boolean;
    has_identity: boolean;
    has_url: boolean;
    protect_urls?: boolean;
    gui_auto_reconnect: boolean;
    gui_active_tunnels_height_px: number;
    refresh_interval: number;
    autoreload: boolean;
    saved_source: boolean;
    pause_on_blur: boolean;
    default_group: string;
  };
  events?: string[];
  source: string;
  profile: string;
  overlay: boolean;
  dark: boolean;
  revision: string;
  rows: Tunnel[];
};
export type Result = Target & {
  action: string;
  reason?: string;
  latency_ms?: number;
};
export type Checks = Record<
  "binary" | "identity" | "host" | "ports" | "csv",
  boolean
>;

export const messages: Record<string, string> = {
  vault: "Cannot access the system keychain. Check your account and saved URLs.",
  browser:
    "Could not open your browser. Copy the URL to your browser.",
  dialog:
    "Could not open the file picker. Use the launcher in the extracted folder and check system permissions.",
  session:
    "Invalid local session. Start TN-LX with the launcher and use the tab it opens.",
  write:
    "Could not save. Check the file name and permissions.",
  catalog_file: "Choose a UTF-8 CSV or TXT file, or a ZIP containing one valid catalog.",
  catalog_size: "Choose a file up to 512 KiB with 1 to 1000 tunnels.",
  duplicate: "This group and service already exist in the file.",
  invalid_row:
    "Check all five fields and use ports between 1 and 65535.",
  json: "JSON must contain a tunnel or a list of valid tunnels.",
  url: "Enter a valid HTTPS URL.",
  network: "Sync failed. Check the source and connection.",
  backup: "No .bak backup exists for this CSV.",
  active: "Disconnect affected tunnels before changing settings.",
  unchanged: "No changes to save.",
  interval: "Use an interval between 1 and 3600 seconds.",
  height: "Choose a height between 48 and 400 pixels.",
  offline: "Engine unavailable. Check your TN-LX Desktop installation.",
  protocol: "Incompatible response. Check your app version.",
  timeout:
    "Engine timed out. Refresh the status before retrying.",
  missing:
    "No configuration. Choose the profile folder containing app_config.json and the CSV to use existing SSH settings. Select just the CSV to keep your current profile.",
  relative: "Saved path is relative. Choose a CSV for this session.",
  profile: "Could not read app_config.json. Check the profile folder.",
  read: "Could not read the CSV or local overlay. Check the files.",
  invalid: "Invalid data or ambiguous service. Check settings.",
  unavailable: "Could not confirm status. Reload the list.",
  stale: "Configuration changed. Refresh and review your selection.",
  limit: "Request or response exceeds 1 MiB.",
  conflict: "Port busy. Existing connection preserved.",
  unsafe:
    "Could not verify the SSH process. Existing connection preserved.",
  stop: "Could not confirm shutdown. Check status.",
  identity: "Check the SSH key location and permissions.",
  binary: "Install OpenSSH and check that it is on your PATH.",
  host: "Check the SSH server configured for this group.",
  auth: "Authentication rejected. Check your username and key in SSH settings. Confirm your public key is registered. Unlock protected keys and enable the SSH agent.",
  agent_refused: "SSH agent refused to sign. Unlock the key and approve the operation in your SSH manager.",
  too_many_keys: "Too many authentication attempts. Select the specific key in SSH settings.",
  key_format:
    "OpenSSH could not recognize the key. Choose an OpenSSH private key in SSH settings. The .pub file contains the public key.",
  key_permissions:
    "OpenSSH rejected the key file permissions. Ask IT to check access to your private key.",
  host_changed:
    "SSH host key changed. Stop and verify the new fingerprint with your team.",
  host_unverified:
    "OpenSSH could not verify the server. Confirm its alias and fingerprint with your team before reconnecting.",
  uncertain: "Result unconfirmed. Reload the list before retrying.",
  cancelled: "Canceled",
  ssh: "Check your connection and SSH authentication.",
  tcp: "Local port did not respond to the TCP test.",
  unknown: "Status unavailable. Refresh the list.",
};
export const describe = (code: unknown) =>
  typeof code === "string" && Object.hasOwn(messages, code)
    ? messages[code]
    : messages.offline;
export const key = (row: Target) => JSON.stringify([row.group, row.service]);
type Response<T> = (T & { ok: true }) | { ok: false; error: string };
export async function request<T>(
  command: string,
  args?: Record<string, unknown>,
): Promise<T> {
  if (
    !localRequest &&
    location.hostname === "127.0.0.1" &&
    location.protocol === "http:" &&
    !("__TAURI_INTERNALS__" in window)
  )
    throw "session";
  const value = localRequest
    ? await localRequest<Response<T>>(command, args)
    : await invoke<Response<T>>(command, args);
  if (value === null) throw "cancelled";
  if (!value.ok) throw value.error;
  return value;
}
export const snapshot = (tick?: string) =>
  request<Snapshot>("snapshot", tick ? { tick } : undefined);
export const choose = (kind: "profile" | "csv") =>
  request<Snapshot>("select_source", { kind });
export const diagnose = () => request<{ checks: Checks }>("doctor");
export const operate = (op: Operation, revision: string, targets: Target[]) =>
  request<{ results: Result[] }>("operate", {
    op,
    revision,
    targets: targets.map(({ group, service }) => ({ group, service })),
  });
