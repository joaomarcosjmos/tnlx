import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  UpdateNotice,
  UpdateButton,
  UpdateSettings,
  useUpdates,
} from "./UpdateNotice";

afterEach(cleanup);
HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
HTMLDialogElement.prototype.close = function () {
  this.open = false;
};

const available = {
  ok: true,
  enabled: true,
  version: "1.5.0",
  lastCheck: 1000,
  nextCheck: 1900,
};
function TestApp({
  request,
  exit = vi.fn(),
  settings = false,
}: {
  request: NonNullable<Parameters<typeof useUpdates>[0]>;
  exit?: () => void;
  settings?: boolean;
}) {
  const updates = useUpdates(request, exit);
  return (
    <>
      <UpdateButton updates={updates} busy={false} />
      <UpdateNotice
        updates={updates}
        active={2}
        busy={false}
        hidden={settings}
      />
      {settings && (
        <UpdateSettings updates={updates} busy={false} close={() => {}} />
      )}
    </>
  );
}
it("warns about active tunnels and requires confirmation", async () => {
  const request = vi.fn().mockResolvedValue(available);
  const exit = vi.fn();
  render(<TestApp request={request} exit={exit} />);
  fireEvent.click(await screen.findByText("Atualizar agora"));
  expect(screen.getByText(/2 túneis ativos/)).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Confirmar reinício"));
  await vi.waitFor(() => expect(exit).toHaveBeenCalledOnce());
  expect(request).toHaveBeenLastCalledWith("restartUpdate", {
    version: "1.5.0",
    confirm: true,
  });
});
it("keeps the small Update button after deferring", async () => {
  const request = vi.fn().mockResolvedValue(available);
  render(<TestApp request={request} />);
  fireEvent.click(await screen.findByText("Mais tarde"));
  expect(screen.queryByText("Atualizar agora")).toBeNull();
  fireEvent.click(screen.getByText("Update"));
  expect(screen.getByText("Confirmar reinício")).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(1);
});
it("checks on focus and shows the verified update in settings", async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce({ ...available, version: null })
    .mockResolvedValueOnce({ ...available, version: null, failed: true })
    .mockResolvedValue(available);
  render(<TestApp request={request} settings />);
  await screen.findByText(/Última verificação/);
  expect(screen.getByText(/Próxima verificação/)).toBeTruthy();
  expect(screen.queryByText("Update")).toBeNull();
  fireEvent.focus(window);
  await screen.findByText(/Não foi possível verificar/);
  expect(request).toHaveBeenLastCalledWith("updateStatus", { check: "focus" });
  fireEvent.click(screen.getByText("Verificar versão"));
  await screen.findByText("Update");
  expect(request).toHaveBeenLastCalledWith("updateStatus", { check: "manual" });
  fireEvent.click(
    screen.getByRole("button", { name: "Atualizar agora", hidden: false })
  );
  expect(screen.getByRole("dialog")).toBeTruthy();
});
