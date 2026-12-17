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
      grupo: "LAB",
      servico: "API",
      porta_local: 8080,
      ip_remoto: "api.test",
      porta_remota: 80,
    },
  ],
  null,
  2,
);

const topics = [
  ["settings", "Configurar SSH", "Abrir configuração SSH", KeyRound],
  ["add", "Criar um túnel", "Abrir novo túnel", Cable],
  ["csv", "Abrir um CSV", "Escolher ficheiro CSV", FolderOpen],
  ["import", "Importar um JSON", "Abrir importação JSON", FileJson],
] as const;
type Topic = (typeof topics)[number][0];

export function InlineGuide({ topic }: { topic: Topic }) {
  const [open, setOpen] = useState(false);
  const title = {
    add: "Como preencher estes campos?",
    settings: "Como configurar o acesso SSH?",
    import: "O que acontece ao importar?",
    csv: "Qual é o formato do CSV?",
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
            Em <b>Gestão</b>, abre <b>Configuração SSH</b> e indica o servidor
            de passagem que a equipa te atribuiu. Se no terminal usas{" "}
            <code>ssh salto-lab</code>, escreve apenas <code>salto-lab</code>.
            Também podes usar <code>ana@bastiao.exemplo.pt</code>.
          </li>
          <li>
            Se já tens uma chave configurada no OpenSSH, podes mantê-la. Se
            precisares de indicar uma chave, seleciona{" "}
            <b>Escolher ficheiro ao rever</b> e escolhe a chave privada no teu
            computador. Nunca coles a chave ou a palavra-passe nos campos.
          </li>
          <li>
            Se usas uma chave protegida, desbloqueia-a no agente do sistema e
            ativa <b>Usar agente SSH</b>. Revê e confirma a alteração. O TN-LX
            não pede palavras-passe nem encaminha o agente para o servidor.
          </li>
          <li>
            Em <b>Servidores por grupo</b>, preenche apenas os ambientes com um
            servidor diferente. Os restantes usam o principal.
          </li>
          <li>
            Clica em <b>Rever alterações</b> e depois em{" "}
            <b>Confirmar alterações</b>. Para verificar o acesso, usa{" "}
            <b>Ligar</b> num serviço autorizado. Se falhar, abre{" "}
            <b>Diagnóstico</b> e confirma o servidor e a chave.
          </li>
        </>
      )}
      {topic === "add" && (
        <>
          <li>
            Em <b>Novo túnel</b>, mantém o destino <b>Local</b> para preservar o
            CSV da equipa. Configura o SSH antes de ligar.
          </li>
          <li>
            Em <b>Grupo</b>, indica o ambiente. Em <b>Serviço</b>, usa um nome
            único nesse grupo. Por exemplo, <code>LAB</code> e <code>API</code>.
          </li>
          <li>
            Escolhe uma <b>Porta local</b> livre, por exemplo <code>8080</code>.
            Em <b>Destino ou IP</b> e <b>Porta remota</b>, indica o endereço e a
            porta do serviço acessível pelo servidor SSH, por exemplo{" "}
            <code>api.test</code> e <code>80</code>.
          </li>
          <li>
            Usa os dados reais da equipa, revê e confirma. Na lista, clica em{" "}
            <b>Ligar</b>. Neste exemplo, o teu cliente usa{" "}
            <code>localhost:8080</code>. Se a porta estiver ocupada, escolhe{" "}
            <b>Resolver</b> e revê a alternativa.
          </li>
          <li>
            Em <b>Porta local</b>, clica no número para copiar só a porta. O
            globo copia a URL HTTP, por exemplo{" "}
            <code>http://localhost:8080</code>, sem abrir a página nem ligar o
            túnel.
          </li>
          <li>
            Clica no ícone de ligação junto ao serviço. Mesmo com o túnel
            inativo, podes escolher e copiar o endereço para o teu cliente. Para
            uma página web, escolhe HTTP ou HTTPS e indica o caminho, por
            exemplo <code>/index.html</code>. Com o túnel ativo, só{" "}
            <b>Abrir no navegador</b> abre a página.
          </li>
        </>
      )}
      {topic === "csv" && (
        <>
          <li>
            Em <b>Gestão</b>, clica em <b>Abrir CSV</b> e escolhe o ficheiro da
            equipa. A lista muda para esta sessão sem copiar as linhas para o
            catálogo anterior.
          </li>
          <li>
            Usa uma linha por serviço, com os campos separados por ponto e
            vírgula, nesta ordem. O cabeçalho é opcional e começa por{" "}
            <code>#</code>.
            <pre>
              <code># grupo;servico;porta_local;ip_remoto;porta_remota</code>
              {"\n"}
              <code>LAB;API;8080;api.test;80</code>
            </pre>
          </li>
          <li>
            Se o ficheiro mudar, usa <b>Recarregar</b>. Para voltar a abri-lo no
            arranque, abre <b>Configuração SSH</b>, expande{" "}
            <b>Preferências de arranque e atualização</b> e marca{" "}
            <b>Usar este CSV no arranque</b>, revê e confirma.
          </li>
        </>
      )}
      {topic === "import" && (
        <>
          <li>
            <strong>
              A importação substitui todas as linhas do ficheiro de destino.
            </strong>{" "}
            Para acrescentar apenas um serviço, usa <b>Novo túnel</b>.
          </li>
          <li>
            Em <b>Gestão</b>, abre <b>Importar JSON</b> e escolhe o destino.{" "}
            <b>Local</b> substitui a tua lista pessoal. <b>Partilhado</b>{" "}
            substitui o CSV base. Confirma o ficheiro antes de continuar.
          </li>
          <li>
            Seleciona um ficheiro JSON ou cola o conteúdo. Usa um objeto ou uma
            lista de objetos como neste exemplo fictício.
            <pre>
              <code>{example}</code>
            </pre>
          </li>
          <li>
            Em <b>Rever alterações</b>, verifica também as remoções. Se algo
            estiver errado, cancela. Ao confirmar, o TN-LX guarda uma cópia{" "}
            <code>.bak</code> do ficheiro anterior, se existir.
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
    <Dialog title="Guia rápido" close={close}>
      <section className="help-guide">
        <p>
          Escolhe uma tarefa. Os exemplos são fictícios e não alteram a tua
          configuração.
        </p>
        {!ready && (
          <section className="guide-setup">
            <p>
              Para guardar alterações, abre um CSV ou escolhe um perfil no ecrã
              inicial.
            </p>
            {missing && (
              <button
                className="action"
                disabled={busy}
                onClick={() => start("initialize")}
              >
                Criar configuração vazia
              </button>
            )}
          </section>
        )}
        {localRequest && (
          <section className="guide-topic">
            <button className="guide-heading" onClick={() => setUpdating(true)}>
              <RefreshCw size={18} />
              Atualizações e catálogo
              <span className="guide-tour-label">Tour</span>
            </button>
          </section>
        )}
        {topics.map(([id, label, action, Icon]) => {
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
          <BookOpen size={17} /> Tour guiado
        </button>
      </section>
    </Dialog>
  );
}
