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
    has_host: boolean;
    has_identity: boolean;
    has_url: boolean;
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
  browser:
    "Não foi possível abrir o navegador. Copia a URL para o teu navegador.",
  dialog:
    "Não foi possível abrir o seletor de ficheiros. Usa o lançador da pasta extraída e confirma se o sistema permite abrir o diálogo.",
  session:
    "A sessão local não é válida. Abre o TN-LX pelo lançador e usa o separador que ele abrir. Evita endereços antigos ou copiados.",
  write:
    "Não foi possível guardar. Confirme o nome e as permissões do ficheiro.",
  catalog_file: "Escolhe um CSV ou TXT em UTF-8, ou um ZIP com um único catálogo. O ficheiro deve conter túneis válidos.",
  catalog_size: "Escolhe um ficheiro até 512 KiB com 1 a 1000 túneis.",
  duplicate: "O grupo e o serviço já existem neste ficheiro.",
  invalid_row:
    "Verifique os cinco campos de cada túnel e as portas entre 1 e 65535.",
  json: "O JSON deve conter um túnel ou uma lista de túneis válidos.",
  url: "Indique um endereço HTTP ou HTTPS válido.",
  network: "A sincronização falhou. Verifique a origem e a ligação.",
  backup: "Não existe uma cópia .bak deste CSV.",
  active: "Desligue os túneis afetados antes de alterar a configuração.",
  unchanged: "Não há alterações para guardar.",
  interval: "O intervalo tem de estar entre 1 e 3600 segundos.",
  height: "Escolha uma altura entre 48 e 400 píxeis.",
  offline: "Motor indisponível. Verifique a instalação do TN-LX Desktop.",
  protocol: "Resposta incompatível. Verifique a versão da aplicação.",
  timeout:
    "O motor demorou a responder. Atualize para confirmar o estado antes de repetir.",
  missing:
    "Sem configuração. Para usar as definições SSH existentes, escolha a pasta de perfil com app_config.json e o CSV. Selecione apenas o CSV para manter o perfil atual.",
  relative: "O caminho guardado é relativo. Escolha o CSV para esta sessão.",
  profile: "Não foi possível ler app_config.json. Verifique a pasta do perfil.",
  read: "Não foi possível ler o CSV ou a sobreposição local. Verifique os ficheiros.",
  invalid: "Dados inválidos ou serviço ambíguo. Verifique a configuração.",
  unavailable: "Não foi possível confirmar o estado. Volte a carregar a lista.",
  stale: "A configuração mudou. Atualize e confirme novamente a seleção.",
  limit: "O pedido ou a resposta excede o limite de 1 MiB.",
  conflict: "Porta ocupada. A ligação existente foi preservada.",
  unsafe:
    "Não foi possível confirmar a identidade do processo SSH. A ligação foi preservada.",
  stop: "Não foi possível confirmar a paragem. Verifique o estado.",
  identity: "Verifique a localização e as permissões da chave SSH.",
  binary: "Instale o cliente OpenSSH e confirme que está disponível no PATH.",
  host: "Verifique o servidor SSH configurado para este grupo.",
  auth: "O servidor recusou a autenticação. Em Configuração SSH, confirma o utilizador e a chave. Se usas uma chave protegida, desbloqueia-a e ativa o agente SSH.",
  agent_refused: "O agente SSH recusou a assinatura. Confirma que a chave está desbloqueada e autoriza a operação no teu gestor SSH.",
  too_many_keys: "O servidor recusou demasiadas tentativas. Em Configuração SSH, escolhe a chave específica para este acesso.",
  key_format:
    "O OpenSSH não reconheceu a chave. Em Configuração SSH, escolhe a chave privada compatível com OpenSSH. O ficheiro .pub contém a chave pública.",
  key_permissions:
    "O OpenSSH recusou as permissões do ficheiro da chave. Pede à informática para verificar o acesso à tua chave privada.",
  host_changed:
    "A chave do servidor SSH mudou. Interrompe a ligação e confirma a nova impressão digital com a equipa responsável.",
  host_unverified:
    "O OpenSSH não conseguiu validar o servidor. Confirma o alias e a impressão digital com a equipa antes de voltar a ligar.",
  uncertain: "Resultado por confirmar. Recarrega a lista antes de repetir.",
  cancelled: "Cancelado",
  ssh: "Verifique a ligação ao servidor e a autenticação SSH.",
  tcp: "A porta local não respondeu ao teste TCP.",
  unknown: "Estado indisponível. Atualize a lista.",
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
