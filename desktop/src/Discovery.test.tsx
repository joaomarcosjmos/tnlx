import React from "react";
import { expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { PrivateCatalog } from "./PrivateCatalog";

it("offers the signed catalog and only configures on explicit selection", async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce({
      ok: true,
      connected: false,
      offers: [
        {
          label: "OneDrive / Catalogos",
          fingerprint: "a".repeat(64),
          version: 1,
          token: "opaque",
          changes: ["LAB / test"],
          existing: 0,
          conflicts: [],
        },
      ],
    })
    .mockResolvedValue({ ok: true, snapshot: { revision: "done" } });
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
  const button = await screen.findByRole("button", {
    name: /Configurar e adicionar 1 túnel/,
  });
  expect(request).toHaveBeenCalledTimes(1);
  expect(screen.getByText("a".repeat(64))).toBeTruthy();
  fireEvent.click(button);
  await vi.waitFor(() => expect(apply).toHaveBeenCalledOnce());
  expect(request).toHaveBeenLastCalledWith("privateCatalog", {
    action: "setup",
    revision: "before",
    token: "opaque",
  });
});
