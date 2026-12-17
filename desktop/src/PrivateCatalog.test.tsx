import React from "react";
import { expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { PrivateCatalog } from "./PrivateCatalog";

it("applies only the proposed additions with one click", async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce({
      ok: true,
      connected: true,
      version: 2,
      changes: ["LAB / test"],
      conflicts: ["busy"],
      token: "draft",
    })
    .mockResolvedValue({
      ok: true,
      connected: true,
      version: 2,
      snapshot: { revision: "done" },
    });
  const apply = vi.fn();
  render(
    <PrivateCatalog
      revision="before"
      busy={false}
      request={request}
      apply={apply}
      exclusive={async (run) => run()}
    />
  );
  fireEvent.click(await screen.findByText("Adicionar 1 túnel"));
  await vi.waitFor(() =>
    expect(apply).toHaveBeenCalledWith({ revision: "done" })
  );
  expect(request).toHaveBeenCalledWith("privateCatalog", {
    action: "apply",
    revision: "before",
    token: "draft",
  });
});
