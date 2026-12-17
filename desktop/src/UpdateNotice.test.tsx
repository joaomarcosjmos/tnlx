import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UpdateNotice } from "./UpdateNotice";

afterEach(cleanup);
it("warns about active tunnels and requires confirmation", async () => {
  const request = vi.fn().mockResolvedValue({ok:true,version:"1.4.0"});
  const exit = vi.fn();
  render(<UpdateNotice request={request} active={2} busy={false} onExit={exit}/>);
  fireEvent.click(await screen.findByText("Atualizar agora"));
  expect(screen.getByText(/2 túneis ativos/)).toBeTruthy();
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Confirmar reinício"));
  await vi.waitFor(() => expect(exit).toHaveBeenCalledOnce());
  expect(request).toHaveBeenLastCalledWith("restartUpdate",{version:"1.4.0",confirm:true});
});
it("can defer without restarting", async () => {
  const request = vi.fn().mockResolvedValue({ok:true,version:"1.4.0"});
  render(<UpdateNotice request={request} active={0} busy={false} onExit={vi.fn()}/>);
  fireEvent.click(await screen.findByText("Mais tarde"));
  expect(screen.queryByText("Atualizar agora")).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});
