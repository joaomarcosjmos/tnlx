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
  fireEvent.click(screen.getByText("Updates and catalog"));
  return start;
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("guides portable users through both updates without changing the catalog", () => {
  const start = begin(true);
  screen.getByText(/Check version/);
  click("Next");
  screen.getByText(/Update now/);
  click("Previous");
  screen.getByText(/15 minutes/);
  click("Next");
  click("Next");
  screen.getByText(/catalogo.tnlx/);
  click("Next");
  screen.getByText(/Search OneDrive/);
  click("Next");
  screen.getByText(/fingerprint/);
  screen.getByText(/Confirm key/);
  click("Next");
  screen.getByText(/Check now/);
  expect(start).not.toHaveBeenCalled();
  expect(localRequest).not.toHaveBeenCalled();
  click("Open Management");
  expect(start).toHaveBeenCalledWith("menu");
});

it("offers profile guidance instead of opening disabled settings", () => {
  const start = begin(false);
  screen.getByText(/profile/);
  for (let i = 0; i < 5; i++) click("Next");
  click("Finish");
  screen.getByText("Quick guide");
  expect(start).not.toHaveBeenCalled();
});
