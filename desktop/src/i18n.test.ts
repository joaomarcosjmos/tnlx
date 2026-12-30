import { expect, it } from "vitest";
import { translations, brazil } from "./translations";
import { previewText, detect, setLanguage, t } from "./i18n";

it.each([
  ["pt-BR", "pt-BR"], ["pt", "pt-PT"], ["pt-PT", "pt-PT"],
  ["es-MX", "es-ES"], ["en-GB", "en-US"], ["fr", "en-US"], ["", "en-US"],
])("resolves %s to %s", (source, expected) => {
  expect(detect(source)).toBe(expected);
});

it("uses the current language without changing dynamic values", () => {
  setLanguage("es-ES");
  expect(t("Tunnels")).toBe("Túneles");
  expect(t("Port {0} is also configured for {1}. Choose a different port for this service.", 8080, "Active")).toContain("Active");
  setLanguage("en-US");
});

it("localizes change descriptions without translating user data", () => {
  setLanguage("pt-PT");
  expect(previewText("Add LAB / Active with local port 8080, destination test:80"))
    .toBe("Adicionar LAB / Active com porta local 8080, destino test:80");
  expect(previewText("LAB / Update · port 8080 busy")).toBe("LAB / Update · porta 8080 ocupada");
  expect(previewText("MCP | Management | operate")).toBe("MCP | Management | Operar");
  setLanguage("en-US");
});

it("preserves interpolation tokens in every locale", () => {
  const tokens = (s: string) => s.match(/\{\d+\}/g)?.sort() ?? [];
  for (const [source, pair] of Object.entries(translations)) {
    for (const text of [...pair, brazil[source] ?? pair[0]]) {
      expect(text.trim()).not.toBe("");
      expect(tokens(text), source).toEqual(tokens(source));
    }
  }
});
