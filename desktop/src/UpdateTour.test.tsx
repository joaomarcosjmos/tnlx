import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Help } from "./Help";
import { localRequest } from "./local";

vi.mock("./local", () => ({ localRequest: vi.fn() }));
afterEach(cleanup);
HTMLDialogElement.prototype.showModal = function () { this.open = true; };
HTMLDialogElement.prototype.close = function () { this.open = false; };

function begin(ready: boolean) {
  const start = vi.fn();
  render(<Help ready={ready} missing={!ready} busy={false}
    close={vi.fn()} replay={vi.fn()} start={start} />);
  fireEvent.click(screen.getByText("Atualizações e catálogo"));
  return start;
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("guides portable users through both updates without changing the catalog", () => {
  const start = begin(true);
  screen.getByText(/Verificar versão/);
  click("Seguinte");
  screen.getByText(/Atualizar agora/);
  click("Anterior");
  screen.getByText(/15 minutos/);
  click("Seguinte");
  click("Seguinte");
  screen.getByText(/catalogo.tnlx/);
  click("Seguinte");
  screen.getByText(/Procurar no OneDrive/);
  click("Seguinte");
  screen.getByText(/impressão digital/);
  screen.getByText(/Confirmar chave/);
  click("Seguinte");
  screen.getByText(/Verificar agora/);
  expect(start).not.toHaveBeenCalled();
  expect(localRequest).not.toHaveBeenCalled();
  click("Abrir Gestão");
  expect(start).toHaveBeenCalledWith("menu");
});

it("offers profile guidance instead of opening disabled settings", () => {
  const start = begin(false);
  screen.getByText(/perfil/);
  for (let i = 0; i < 5; i++) click("Seguinte");
  click("Concluir");
  screen.getByText("Guia rápido");
  expect(start).not.toHaveBeenCalled();
});
