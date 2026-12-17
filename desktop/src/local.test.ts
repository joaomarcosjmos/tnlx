import { afterEach, expect, it, vi } from "vitest";
import { connectLocal } from "./local";

afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
  history.replaceState(null, "", "/");
});
it("uses the current session on loopback only", async () => {
  const token = "a".repeat(43);
  const call = vi
    .fn()
    .mockResolvedValue({ ok: true, json: async () => ({ ok: true }) });
  vi.stubGlobal("fetch", call);
  history.replaceState(null, "", "/#tnlx=" + token);
  const channel = connectLocal("127.0.0.1");
  expect(location.hash).toBe("");
  expect(connectLocal("example.org")).toBeUndefined();
  expect(channel).toBeTruthy();
  await channel!("snapshot");
  expect(call).toHaveBeenCalledWith(
    "/invoke",
    expect.objectContaining({
      method: "POST",
      headers: expect.objectContaining({ Authorization: "Bearer " + token }),
      body: JSON.stringify({ command: "snapshot", args: {} }),
    }),
  );
  expect(connectLocal("127.0.0.1")).toBeTruthy();
});
it("does not start local transport without explicit launch", () => {
  expect(connectLocal("127.0.0.1")).toBeUndefined();
});

it("distinguishes a rejected browser session from an SSH error", async () => {
  history.replaceState(null, "", "/#tnlx=" + "a".repeat(43));
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 403 }));
  await expect(connectLocal("127.0.0.1")!("snapshot")).rejects.toBe("session");
});
