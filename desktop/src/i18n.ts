import { useEffect, useState } from "react";
import { localRequest } from "./local";
import { brazil, translations } from "./translations";

export const languages = {
  "en-US": "English (US)",
  "pt-PT": "Português (Portugal)",
  "pt-BR": "Português (Brasil)",
  "es-ES": "Español (España)",
} as const;
type Locale = keyof typeof languages;
type Choice = Locale | "auto";
const key = "tnlx-language";
const valid = (value: unknown): Choice =>
  typeof value === "string" && Object.hasOwn(languages, value) ? value as Locale : "auto";

export function detect(tag: string): Locale {
  try {
    const { language, region } = new Intl.Locale(tag);
    if (language === "pt") return region === "BR" ? "pt-BR" : "pt-PT";
    if (language === "es") return "es-ES";
  } catch {
    // Invalid or unavailable browser locale.
  }
  return "en-US";
}

export let locale: Locale = "en-US";
export function setLanguage(choice: Choice) {
  locale = choice === "auto" ? detect(navigator.language) : choice;
  document.documentElement.lang = locale;
}

export function t(source: string, ...args: unknown[]) {
  const pair = Object.hasOwn(translations, source) ? translations[source] : undefined;
  const text = !pair || locale === "en-US" ? source
    : locale === "es-ES" ? pair[1]
    : locale === "pt-BR" ? brazil[source] ?? pair[0] : pair[0];
  return args.length ? text.replace(/\{(\d+)\}/g, (_, i) => String(args[Number(i)])) : text;
}

function read() {
  try {
    return localRequest ? "auto" : valid(localStorage.getItem(key));
  } catch {
    return "auto";
  }
}

export function useLanguage() {
  const [choice, change] = useState<Choice>(() => {
    const start = read();
    setLanguage(start);
    return start;
  });
  const [, refresh] = useState(locale);
  const [failed, fail] = useState(false);
  const [pending, wait] = useState(Boolean(localRequest));
  useEffect(() => {
    if (!localRequest) return;
    let active = true;
    localRequest<{ language: string }>("language").then(result => {
      if (!active) return;
      const saved = valid(result.language);
      setLanguage(saved);
      change(saved);
    }).catch(() => {}).finally(() => { if (active) wait(false); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (choice !== "auto") return;
    const update = () => {
      setLanguage("auto");
      refresh(locale);
    };
    window.addEventListener("languagechange", update);
    return () => window.removeEventListener("languagechange", update);
  }, [choice]);
  async function select(value: string) {
    const next = valid(value);
    setLanguage(next);
    change(next);
    fail(false);
    try {
      if (localRequest) {
        wait(true);
        const result = await localRequest<{ ok: boolean }>("language", { language: next });
        fail(!result.ok);
      } else {
        localStorage.setItem(key, next);
      }
    } catch {
      fail(true);
    } finally {
      wait(false);
    }
  }
  return { choice, select, pending, failed };
}

// The bridge also serves older clients. Match complete, known message formats
// and interpolate the original service identifiers and destinations verbatim.
const previewPatterns: [RegExp, string][] = [
  [/^Add (.+) with local port (\d+), destination (\S+)$/, "Add {0} with local port {1}, destination {2}"],
  [/^Edit (.+)\. Previously, local port (\d+), destination (\S+)\. Now, local port (\d+), destination (\S+)$/, "Edit {0}. Previously, local port {1}, destination {2}. Now, local port {3}, destination {4}"],
  [/^Remove (.+ \/ .+)$/, "Remove {0}"],
  [/^(.+)\. Local port from (\d+) to (\d+)$/, "{0}. Local port from {1} to {2}"],
];

export function previewText(line: string) {
  if (locale === "en-US") return line;
  const policy = /^MCP \| (.+) \| (off|diagnostic|read|operate|manage)$/.exec(line);
  if (policy) {
    const levels: Record<string, string> = {
      off: "Disabled", diagnostic: "Diagnostics", read: "Read only", operate: "Operate", manage: "Manage",
    };
    return "MCP | " + policy[1] + " | " + t(levels[policy[2]]);
  }
  const port = /^(.+) · port (\d+)( busy| repeated| · \S+)$/.exec(line);
  if (port) {
    const suffix = port[3];
    return port[1] + " · " + (suffix.startsWith(" · ")
      ? t("port {0}", port[2]) + suffix
      : t("port {0}" + suffix, port[2]));
  }
  const conflict = /^(.+) · (existing configuration differs|conflicting entries in file|duplicate destination in this environment)$/.exec(line);
  if (conflict) return conflict[1] + " · " + t(conflict[2]);
  for (const [pattern, template] of previewPatterns) {
    const match = pattern.exec(line);
    if (match) return t(template, ...match.slice(1));
  }
  return t(line);
}
