import { t } from "./i18n";
import React, { useState } from "react";
import {
  BookOpen,
  Cable,
  RefreshCw,
  Minus,
  FileJson,
  FolderOpen,
  KeyRound,
  Plus,
} from "lucide-react";
import { Tour } from "./Tour";
import { localRequest } from "./local";
import { Dialog } from "./TunnelActions";

export const example = JSON.stringify(
  [
    {
      group: "LAB",
      service: "API",
      local_port: 8080,
      remote_ip: "api.test",
      remote_port: 80,
    },
  ],
  null,
  2,
);

const topics = () => ([
  ["settings", t("Set up SSH"), t("Open SSH settings"), KeyRound],
  ["add", t("Create a tunnel"), t("Open new tunnel"), Cable],
  ["csv", t("Open a CSV"), t("Choose CSV file"), FolderOpen],
  ["import", t("Import JSON data"), t("Open JSON import"), FileJson],
] as const);
type Topic = (ReturnType<typeof topics>)[number][0];

export function InlineGuide({ topic }: { topic: Topic }) {
  const [open, setOpen] = useState(false);
  const title = {
    add: t("How do I fill in these fields?"),
    settings: t("How do I set up SSH access?"),
    import: t("What happens when I import?"),
    csv: t("What is the CSV format?"),
  }[topic];
  return (
    <section className="inline-guide">
      <button
        className="guide-heading"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <BookOpen size={16} />
        {title}
        {open ? <Minus size={16} /> : <Plus size={16} />}
      </button>
      {open && <GuideSteps topic={topic} />}
    </section>
  );
}

function GuideSteps({ topic }: { topic: Topic }) {
  return (
    <ol className="guide-steps">
      {topic === "settings" && (
        <>
          <li>
            {t("In")} <b>{t("Management")}</b>{t(", open")} <b>{t("SSH settings")}</b> {t("and enter the bastion assigned by your team. If you normally run")}{" "}
            <code>ssh lab-jump</code>{t(", enter only")} <code>lab-jump</code>{t(". You can also use")} <code>ana@bastion.example.test</code>.
          </li>
          <li>
            {t("Keep your existing OpenSSH key or select")}{" "}
            <b>{t("Choose file during review")}</b> {t("to pick a private key on this computer. Never paste key contents or passwords into these fields.")}
          </li>
          <li>
            {t("For a protected key, unlock it in your system agent and enable")} <b>{t("Use SSH agent")}</b>{t(". Review and confirm the change. TN-LX never asks for passwords or forwards the agent to the server.")}
          </li>
          <li>
            {t("In")} <b>{t("Servers by group")}</b>{t(", enter only exceptions. Other groups use the default server.")}
          </li>
          <li>
            {t("Click")} <b>{t("Review changes")}</b> {t("and then")}{" "}
            <b>{t("Confirm changes")}</b>{t(". To check access, click")}{" "}
            <b>{t("Connect")}</b> {t("on an authorized service. If it fails, open")}{" "}
            <b>{t("Diagnostics")}</b> {t("and check the server and key.")}
          </li>
        </>
      )}
      {topic === "add" && (
        <>
          <li>
            {t("In")} <b>{t("New tunnel")}</b>{t(", keep the destination set to")} <b>{t("Local")}</b> {t("to preserve the team CSV. Configure SSH before connecting.")}
          </li>
          <li>
            {t("In")} <b>{t("Group")}</b>{t(", enter the environment. In")} <b>{t("Service")}</b>{t(", use a unique name within the group. For example,")} <code>LAB</code> {t("and")} <code>API</code>.
          </li>
          <li>
            {t("Choose an available")} <b>{t("Local port")}</b> {t("such as")} <code>8080</code>{t(". In")} <b>{t("Destination or IP")}</b> {t("and")} <b>{t("Remote port")}</b>{t(", enter the address and port reachable from the SSH server, for example")}{" "}
            <code>api.test</code> {t("and")} <code>80</code>.
          </li>
          <li>
            {t("Use your team's settings, review and confirm. In the list, click")}{" "}
            <b>{t("Connect")}</b>{t(". In this example, your client uses")}{" "}
            <code>localhost:8080</code>{t(". If the port is busy, click")}{" "}
            <b>{t("Resolve")}</b> {t("and review the alternative.")}
          </li>
          <li>
            {t("In")} <b>{t("Local port")}</b>{t(", click the number to copy just the port. The globe copies the HTTP URL, for example")}{" "}
            <code>http://localhost:8080</code>{t(", without opening the page or starting the tunnel.")}
          </li>
          <li>
            {t("Click the link icon beside the service to copy its address even while disconnected. For a web page, choose HTTP or HTTPS and enter a path such as")} <code>/index.html</code>{t(". When connected, click")}{" "}
            <b>{t("Open in browser")}</b> {t("to visit the page.")}
          </li>
        </>
      )}
      {topic === "csv" && (
        <>
          <li>
            {t("In")} <b>{t("Management")}</b>{t(", click")} <b>{t("Open CSV")}</b> {t("and choose the team file. This switches the list for this session and preserves your previous catalog.")}
          </li>
          <li>
            {t("Use one line per service. Separate the fields with semicolons in the order shown. The optional header starts with")}{" "}
            <code>#</code>.
            <pre>
              <code># group;service;local_port;remote_ip;remote_port</code>
              {"\n"}
              <code>LAB;API;8080;api.test;80</code>
            </pre>
          </li>
          <li>
            {t("If the file changes, click")} <b>{t("Reload")}</b>{t(". To reopen it at startup, open")} <b>{t("SSH settings")}</b>{t(", expand")}{" "}
            <b>{t("Startup and refresh settings")}</b> {t("and select")}{" "}
            <b>{t("Use this CSV at startup")}</b>{t(", then review and confirm.")}
          </li>
        </>
      )}
      {topic === "import" && (
        <>
          <li>
            <strong>
              {t("Importing replaces all rows in the destination file.")}
            </strong>{" "}
            {t("To add a single service, use")} <b>{t("New tunnel")}</b>.
          </li>
          <li>
            {t("In")} <b>{t("Management")}</b>{t(", open")} <b>{t("Import JSON")}</b> {t("and select the destination.")}{" "}
            <b>{t("Local")}</b> {t("replaces your personal list.")} <b>{t("Shared")}</b>{" "}
            {t("replaces the base CSV. Check the file before continuing.")}
          </li>
          <li>
            {t("Select a JSON file or paste an object or array of objects like this example.")}
            <pre>
              <code>{example}</code>
            </pre>
          </li>
          <li>
            {t("In")} <b>{t("Review changes")}</b>{t(", check for removals too. Cancel if anything looks wrong. TN-LX saves a backup")}{" "}
            <code>.bak</code> {t("of the previous file if one exists.")}
          </li>
        </>
      )}
    </ol>
  );
}

export function Help({
  ready,
  missing,
  busy,
  close,
  replay,
  start,
}: {
  ready: boolean;
  missing: boolean;
  busy: boolean;
  close: () => void;
  replay: () => void;
  start: (topic: Topic | "initialize" | "menu") => void;
}) {
  const [active, setActive] = useState<Topic>();
  const [updating, setUpdating] = useState(false);
  if (updating) {
    const back = () => setUpdating(false);
    return (
      <Tour
        ready={ready}
        empty={false}
        updates
        dismiss={back}
        help={back}
        manage={ready && !busy ? () => start("menu") : undefined}
      />
    );
  }
  return (
    <Dialog title={t("Quick guide")} close={close}>
      <section className="help-guide">
        <p>
          {t("Choose a task. These examples use fictional data and leave your settings intact.")}
        </p>
        {!ready && (
          <section className="guide-setup">
            <p>
              {t("To save changes, open a CSV or choose a profile on the home screen.")}
            </p>
            {missing && (
              <button
                className="action"
                disabled={busy}
                onClick={() => start("initialize")}
              >
                {t("Create empty configuration")}
              </button>
            )}
          </section>
        )}
        {localRequest && (
          <section className="guide-topic">
            <button className="guide-heading" onClick={() => setUpdating(true)}>
              <RefreshCw size={18} />
              {t("Updates and catalog")}
              <span className="guide-tour-label">{t("Tour")}</span>
            </button>
          </section>
        )}
        {topics().map(([id, label, action, Icon]) => {
          const open = active === id;
          return (
            <section className="guide-topic" key={id}>
              <button
                className="guide-heading"
                aria-expanded={open}
                aria-controls={"help-" + id}
                onClick={() => setActive(open ? undefined : id)}
              >
                <Icon size={18} />
                {label}
                {open ? <Minus size={16} /> : <Plus size={16} />}
              </button>
              <section id={"help-" + id} hidden={!open}>
                {open && (
                  <>
                    <GuideSteps topic={id} />
                    {(ready || id === "csv") && (
                      <button
                        className="metal"
                        disabled={busy}
                        onClick={() => start(id)}
                      >
                        <Icon size={16} />
                        {action}
                      </button>
                    )}
                  </>
                )}
              </section>
            </section>
          );
        })}
        <button className="guide-replay" onClick={replay}>
          <BookOpen size={17} /> {t("Guided tour")}
        </button>
      </section>
    </Dialog>
  );
}
