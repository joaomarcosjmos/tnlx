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

const steps = [
  [
    ".status-cards",
    "Filtra por estado",
    "Escolhe um cartão para filtrar a lista. Clica de novo para voltar a todos. Em Conflitos, usa Resolver para escolher outra porta local.",
  ],
  [
    ".search",
    "Encontra um serviço",
    "Pesquisa pelo nome ou pela porta. Seleciona várias linhas para ligar, desligar ou testar os serviços em conjunto.",
  ],
  [
    '[aria-label="Gestão"]',
    "Configura o acesso",
    "Em Gestão, abre o CSV da equipa e configura o servidor SSH. Podes usar um servidor diferente para cada grupo.",
  ],
  [
    ".refresh",
    "Atualiza sem interromper",
    "Recarregar relê o CSV e o estado das ligações. Para reiniciar ligações ativas, usa Gestão e confirma os serviços. Em Ajuda e tour, consulta os exemplos ou repete o tour.",
  ],
];
const setup = [
  [
    ".message",
    "Começa pelo teu perfil",
    "Se já usas o TN-LX, escolhe a pasta com app_config.json e o CSV. Também podes criar uma configuração vazia.",
  ],
  [
    '[aria-label="Ajuda e tour"]',
    "Continua quando quiseres",
    "Depois de abrir o perfil, configura o acesso SSH em Gestão. Volta a este tour para conhecer os filtros e as ações da lista.",
  ],
];
function updateSteps(ready: boolean) {
  const management = '[aria-label="Gestão"]';
  return [
    [
      ".brand",
      "Verifica a versão",
      ready
        ? "A versão aparece junto ao logótipo. Em Gestão, abre Aplicação TN-LX e escolhe Verificar versão. A consulta automática ocorre a cada 15 minutos e ao regressar, se passaram pelo menos 5 minutos."
        : "A versão aparece junto ao logótipo. Abre o teu perfil ou cria uma configuração para aceder a Gestão. Em Aplicação TN-LX, escolhe Verificar versão.",
    ],
    [
      ".brand",
      "Quando aparecer Update",
      "Após a verificação, clica em Update ao lado da versão ou em Atualizar agora no aviso. Revê as ligações ativas antes de confirmar o reinício. Se escolheres Mais tarde, o lançador atualiza na próxima abertura.",
    ],
    [
      ".brand",
      "Prepara o OneDrive",
      "Abre a pasta partilhada no OneDrive. Adiciona um atalho, se disponível, e confirma que catalogo.tnlx aparece no Explorador ou no Finder. Se só tiveres acesso pelo navegador, pede ao responsável uma cópia assinada.",
    ],
    [
      management,
      "Associa a pasta",
      "Em Gestão, abre Catálogo privado e seleciona Procurar no OneDrive. Confere a conta e a pasta. Se necessário, usa Escolher pasta. Uma cópia manual só recebe novidades quando substituíres o ficheiro por uma versão mais recente.",
    ],
    [
      management,
      "Confirma a origem",
      "Confere a impressão digital com o responsável por outro canal. Se coincidir, revê as alterações e usa Configurar e adicionar ou Configurar catálogo. Se escolheste a pasta manualmente, usa Confirmar chave.",
    ],
    [
      management,
      "Mantém o catálogo atualizado",
      "Com a lista aberta, o TN-LX verifica o ficheiro a cada minuto. Para consultar já, usa Verificar agora. Quando houver novidades, escolhe Ver alterações e depois Adicionar. Os túneis existentes são preservados e os conflitos ficam pendentes.",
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
    ? setup
    : empty
      ? [
          [
            ".message",
            "Adiciona um serviço",
            "Usa Novo túnel para criar o primeiro serviço ou importa uma lista JSON. Revê os destinos antes de guardar.",
          ],
          ...steps.slice(2),
        ]
      : steps;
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
        {updates ? "Atualizações e catálogo" : "Tour guiado"}
        <span>
          {index + 1} de {list.length}
        </span>
      </section>
      <section aria-live="polite">
        <h2 id="tour-title">{title}</h2>
        <p id="tour-desc">{copy}</p>
      </section>
      {!updates && (
        <button className="tour-help" onClick={help}>
          <BookOpen size={15} />
          Abrir guia rápido
        </button>
      )}
      <section className="steps">
        {list.map(([, id], i) => (
          <i key={id} className={index >= i ? "done" : ""} />
        ))}
      </section>
      <section className="tour-actions">
        <button onClick={dismiss}>{updates ? "Sair do tour" : "Saltar tour"}</button>
        {index > 0 && (
          <button aria-label="Anterior" onClick={previous}>
            Anterior
          </button>
        )}
        <button className="metal" onClick={next}>
          {last ? (manage ? "Abrir Gestão" : "Concluir") : "Seguinte"}
          {last && <Check size={16} />}
        </button>
      </section>
    </dialog>
  );
}
