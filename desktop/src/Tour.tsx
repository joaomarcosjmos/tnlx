import { t } from "./i18n";
import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { BookOpen, Check, Map } from "lucide-react";
import { localRequest } from "./local";

const storageKey = "tnlx-tour-v1";
function seen() {
  try {
    return localStorage.getItem(storageKey) === "seen";
  } catch {
    return false;
  }
}
export function useTour() {
  const [open, setOpen] = useState(() => !localRequest && !seen());
  useEffect(() => {
    if (!localRequest) return;
    let cancelled = false;
    localRequest<{ seen: boolean }>("tour")
      .then((r) => {
        if (!cancelled && !r.seen) setOpen(true);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);
  function dismiss() {
    setOpen(false);
    if (localRequest)
      void localRequest("tour", { dismiss: true }).catch(() => {});
    else
      try {
        localStorage.setItem(storageKey, "seen");
      } catch {
        /* Private browsing. */
      }
  }
  return { open, show: () => setOpen(true), dismiss };
}

const steps = () => ([
  [
    ".status-cards",
    t("Filter by status"),
    t("Select a card to filter the list. Click it again to see all tunnels. Under Conflicts, choose Resolve to pick another local port."),
  ],
  [
    ".search",
    t("Find a service"),
    t("Search by name or port. Select multiple rows to connect, disconnect or test services together."),
  ],
  [
    '[data-tour="management"]',
    t("Set up access"),
    t("Open your team CSV in Management and configure SSH. You can use a different server for each group."),
  ],
  [
    ".refresh",
    t("Refresh without disconnecting"),
    t("Reload refreshes the CSV and connection status. To restart active connections, confirm the services in Management. Open Help and tour for examples or to replay the tour."),
  ],
]);
const setup = () => ([
  [
    ".message",
    t("Start with your profile"),
    t("If you already use TN-LX, choose the folder containing app_config.json and your CSV. You can also create an empty configuration."),
  ],
  [
    '[data-tour="help"]',
    t("Continue anytime"),
    t("After opening the profile, set up SSH in Management. Return to this tour to learn about filters and actions."),
  ],
]);
function updateSteps(ready: boolean) {
  const management = '[data-tour="management"]';
  return [
    [
      ".brand",
      t("Check your version"),
      ready
        ? t("Find your version next to the logo. In Management, open TN-LX application and select Check version. Automatic checks run every 15 minutes and on return after at least 5 minutes.")
        : t("Find your version next to the logo. Open or create a profile to access Management. Under TN-LX application, select Check version."),
    ],
    [
      ".brand",
      t("When Update appears"),
      t("Click Update beside the version or Update now in the notification. Review active connections before restarting. Choose Later to update at the next launch."),
    ],
    [
      ".brand",
      t("Prepare OneDrive"),
      t("Open the shared OneDrive folder. Add a shortcut if available and check for catalogo.tnlx in File Explorer or Finder. If you only have browser access, ask the owner for a signed copy."),
    ],
    [
      management,
      t("Link the folder"),
      t("In Management, open Private catalog and select Search OneDrive. Check the account and folder or select Choose folder. For manual copies, replace the file to get updates."),
    ],
    [
      management,
      t("Verify the source"),
      t("Check the fingerprint with the owner through a separate channel. If it matches, review changes and select Set up and add or Set up catalog. For a manually selected folder, choose Confirm key."),
    ],
    [
      management,
      t("Keep the catalog up to date"),
      t("TN-LX checks the file every minute while the list is open. Select Check now to refresh. When updates appear, select View changes and Add. Existing tunnels are preserved and conflicts remain pending."),
    ],
  ];
}

export function Tour({
  dismiss,
  help,
  ready,
  empty,
  updates = false,
  manage,
}: {
  updates?: boolean;
  manage?: () => void;
  dismiss: () => void;
  help: () => void;
  ready: boolean;
  empty: boolean;
}) {
  const list = updates ? updateSteps(ready) : !ready
    ? setup()
    : empty
      ? [
          [
            ".message",
            t("Add a service"),
            t("Choose New tunnel to create your first service or import a JSON list. Review destinations before saving."),
          ],
          ...steps().slice(2),
        ]
      : steps();
  const [index, setIndex] = useState(0);
  const [selector, title, copy] = list[index];
  const ref = useRef<HTMLDialogElement>(null);
  const last = index === list.length - 1;
  const next = () => (last ? (manage ?? dismiss)() : setIndex(index + 1));
  const previous = () => setIndex(Math.max(0, index - 1));
  useLayoutEffect(() => {
    const el = ref.current!;
    const focused = document.activeElement;
    el.showModal();
    el.querySelector<HTMLButtonElement>(".metal")?.focus({
      preventScroll: true,
    });
    return () => {
      el.close();
      if (focused instanceof HTMLElement && focused.isConnected)
        focused.focus({ preventScroll: true });
    };
  }, []);
  useLayoutEffect(() => {
    const el = ref.current!;
    const glow = el.querySelector<HTMLElement>(".spot")!;
    const target = document.querySelector<HTMLElement>(selector);
    const position = () => {
      const rect = target?.getBoundingClientRect();
      const w = el.offsetWidth,
        h = el.offsetHeight;
      const clamp = (n: number, max: number) =>
        Math.max(14, Math.min(max - 14, n));
      let left = (innerWidth - w) / 2,
        top = (innerHeight - h) / 2;
      glow.hidden = !rect || !rect.width;
      if (rect && rect.width) {
        Object.assign(glow.style, {
          left: rect.left - 5 + "px",
          top: rect.top - 5 + "px",
          width: rect.width + 10 + "px",
          height: rect.height + 10 + "px",
        });
        left = rect.left + (rect.width - w) / 2;
        if (rect.bottom + h + 36 < innerHeight) top = rect.bottom + 20;
        else if (rect.top > h + 36) top = rect.top - h - 20;
        else if (rect.right + w + 36 < innerWidth) {
          left = rect.right + 20;
          top = rect.top - 30;
        }
      }
      el.style.left = clamp(left, innerWidth - w) + "px";
      el.style.top = clamp(top, innerHeight - h) + "px";
    };
    target?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    position();
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [selector, index]);
  return (
    <dialog
      className="tour"
      ref={ref}
      aria-labelledby="tour-title"
      aria-describedby="tour-desc"
      onCancel={(e) => {
        e.preventDefault();
        dismiss();
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") next();
        if (e.key === "ArrowLeft") previous();
      }}
    >
      <span className="spot" aria-hidden="true" />
      <section className="tour-head">
        <Map size={18} />
        {updates ? t("Updates and catalog") : t("Guided tour")}
        <span>
          {index + 1} {t("of")} {list.length}
        </span>
      </section>
      <section aria-live="polite">
        <h2 id="tour-title">{title}</h2>
        <p id="tour-desc">{copy}</p>
      </section>
      {!updates && (
        <button className="tour-help" onClick={help}>
          <BookOpen size={15} />
          {t("Open quick guide")}
        </button>
      )}
      <section className="steps">
        {list.map(([, id], i) => (
          <i key={id} className={index >= i ? "done" : ""} />
        ))}
      </section>
      <section className="tour-actions">
        <button onClick={dismiss}>{updates ? t("Exit tour") : t("Skip tour")}</button>
        {index > 0 && (
          <button aria-label={t("Previous")} onClick={previous}>
            {t("Previous")}
          </button>
        )}
        <button className="metal" onClick={next}>
          {last ? (manage ? t("Open Management") : t("Finish")) : t("Next")}
          {last && <Check size={16} />}
        </button>
      </section>
    </dialog>
  );
}
