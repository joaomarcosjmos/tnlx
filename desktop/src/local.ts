// The browser launcher supplies an ephemeral token in the URL fragment.
// Only the tab keeps it across reloads. Tauri always uses native IPC.
export function connectLocal(hostname: string) {
  if (
    hostname !== "127.0.0.1" ||
    location.protocol !== "http:" ||
    "__TAURI_INTERNALS__" in window
  )
    return;
  const token =
    new URLSearchParams(location.hash.slice(1)).get("tnlx") ??
    sessionStorage.getItem("tnlx-session");
  if (!token || !/^[a-zA-Z0-9_-]{43}$/.test(token)) return;
  sessionStorage.setItem("tnlx-session", token);
  history.replaceState(null, "", "/");
  return async function localRequest<T>(
    command: string,
    args: Record<string, unknown> = {},
  ): Promise<T> {
    const response = await fetch("/invoke", {
      method: "POST",
      mode: "same-origin",
      credentials: "omit",
      redirect: "error",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({ command, args }),
    });
    if (response.status === 403) throw "session";
    if (!response.ok) throw response.status === 413 ? "limit" : "offline";
    return response.json();
  };
}
export const localRequest = connectLocal(location.hostname);
