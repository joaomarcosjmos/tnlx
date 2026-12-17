<div align="center">

<img src="desktop/src-tauri/icons/icon.png" width="82" alt="Logótipo do TN-LX">

# TN-LX

**Túneis SSH no teu computador, com uma interface local, uma CLI e ferramentas para assistentes de IA.**

[![Versão](https://img.shields.io/badge/vers%C3%A3o-1.4.4-2563eb?style=flat-square)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-0f766e?style=flat-square)](LICENSE)
[![Mantido por João Silva](https://img.shields.io/badge/mantido_por-Jo%C3%A3o_Silva-172554?style=flat-square&logo=github)](https://github.com/joaomarcosjmos)
[![MCP](https://img.shields.io/badge/MCP-17_ferramentas-6d28d9?style=flat-square)](#assistentes-e-mcp)

[**Começar**](#primeiro-arranque) · [**Configurar SSH**](#configuração-ssh) · [**Ligar um assistente**](#assistentes-e-mcp) · [**Arquitetura**](#arquitetura) · [**Resolver problemas**](#resolver-problemas)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/preview-dark.png">
  <img src="desktop/preview-light.png" alt="Painel do TN-LX com os ambientes LAB e TEST, três túneis ativos, quatro inativos e um conflito de porta" width="100%">
</picture>

<sub>Interface com dados simulados · <a href="desktop/preview-light.png">Tema claro</a> · <a href="desktop/preview-dark.png">Tema escuro</a></sub>

</div>

## Primeiro arranque

O TN-LX dá um nome a cada ligação. Em vez de memorizar as portas de vários ambientes, procura **LAB / PostgreSQL**, clica em **Ligar** e usa a porta local no teu cliente de base de dados. Podes acompanhar a mesma ligação no terminal ou através de um assistente.

Escolhe o teu sistema em [GitHub Releases](https://github.com/joaomarcosjmos/tnlx/releases). Os pacotes portáteis abrem a interface no navegador e guardam o perfil na tua conta de utilizador.

| Sistema | Pacote portátil | Depois de extrair o ZIP |
| --- | --- | --- |
| Windows x64 ou ARM64 | `TN-LX-Windows.zip` | Abre `Iniciar Windows.cmd`. O pacote inclui Python. |
| macOS Intel ou Apple Silicon | `TN-LX-Mac.zip` | Abre `Iniciar Mac.command`. O primeiro arranque usa Internet para preparar o Python com o uv incluído. |
| Linux | [Código-fonte](#desenvolvimento) | Compila a interface e executa o ficheiro `.pyz`. |

> [!TIP]
> O botão **Code** do GitHub descarrega o código-fonte. Para abrir a aplicação com dois cliques, escolhe o ZIP do teu sistema nos anexos da versão.

1. Extrai a pasta completa e abre o lançador. Mantém a janela do terminal aberta enquanto usas a interface.
2. Escolhe **Criar configuração** para começar com uma lista vazia ou **Escolher CSV** para usar um catálogo autorizado. Os pacotes públicos não incluem destinos privados.
3. Abre **Gestão**, entra em **Configuração SSH** e indica o servidor de passagem.
4. Adiciona um serviço em **Novo túnel**, revê os valores e confirma. Seleciona **Ligar** quando quiseres iniciar a ligação.
5. Clica no número para copiar a porta. Para serviços web, o globo copia `http://localhost:porta`. Para PostgreSQL ou Redis, usa o cliente do serviço com o endereço local e a porta indicada.

Para terminar, desliga os túneis que já não precisas de usar e escolhe **Sair da sessão**. Um processo SSH independente pode continuar ativo depois de fechares a interface.

## Configuração SSH

Precisas do cliente OpenSSH, de acesso autorizado ao servidor de passagem e, quando aplicável, da VPN da tua organização. O servidor de passagem é a máquina através da qual o SSH chega ao serviço de destino.

| Se já usas… | Em **Configuração SSH** |
| --- | --- |
| `ssh salto-lab` no terminal | Seleciona o alias detetado ou escreve `salto-lab`. |
| `ssh ana@bastiao.example.test` | Introduz apenas `ana@bastiao.example.test`. |
| Uma chave específica | Em **Chave SSH**, escolhe **Escolher ficheiro ao rever**. Seleciona a chave privada no teu computador. |
| Uma chave protegida por frase-passe | Desbloqueia a chave no agente do sistema e ativa **Usar agente SSH**. A opção aplica-se ao perfil inteiro. |
| Um bastião diferente por ambiente | Em **Servidores por grupo**, indica só as exceções. Os restantes grupos usam o servidor principal. |

O TN-LX procura aliases simples em `~/.ssh/config`. Se o alias estiver num ficheiro incluído, podes escrevê-lo manualmente. A ligação automática usa `BatchMode` e não pede palavras-passe. O agente é opcional e o encaminhamento do agente está desativado.

> [!IMPORTANT]
> Confirma a impressão digital do servidor com a equipa responsável antes da primeira ligação. Se a identidade do servidor mudar, interrompe a tentativa e confirma a alteração. Nunca coloques chaves privadas, palavras-passe ou o endereço da sessão num chat ou numa issue.

## Catálogo de túneis

O CSV usa cinco campos separados por ponto e vírgula. Estes nomes são fictícios. Substitui os destinos pelos que o teu servidor SSH consegue alcançar.

```csv
# grupo;servico;porta_local;ip_remoto;porta_remota
LAB;API;18080;api.example.test;8080
LAB;PostgreSQL;15432;db.example.test;5432
TEST;API;28080;api-test.example.test;8080
```

Por exemplo, depois de ligares `LAB/PostgreSQL`, configura o cliente com o endereço `127.0.0.1` e a porta `15432`. O SSH encaminha a ligação para `db.example.test` na porta `5432`. A autenticação na base de dados continua a ser necessária.

| Ficheiro | Para que serve |
| --- | --- |
| `tuneis.csv` | Lista base. Ativa **Usar este CSV no arranque** para voltar a abrir uma lista escolhida. |
| `tuneis.local.csv` | Alterações pessoais junto do CSV base. Para um catálogo chamado `equipa.csv`, usa `equipa.local.csv`. |
| `app_config.json` | Preferências, servidor SSH, exceções por grupo e referência à chave. |

Os lançadores usam `%APPDATA%\tnlx` no Windows e `~/Library/Application Support/tnlx` no macOS. Guarda os dados pessoais fora do repositório. Para alternar entre a interface e o assistente, usa a mesma pasta de perfil e o mesmo CSV em ambos.

Em **Ajuda e tour**, escolhe **Atualizações e catálogo**. O novo tour da versão portátil explica em seis passos como verificar a versão, associar uma pasta do OneDrive, confirmar a chave e rever novos túneis. No fim, podes abrir a Gestão se já tiveres um perfil configurado.

### Atualizar um catálogo existente

Em **Gestão**, escolhe **Atualizar catálogo** e seleciona um CSV ou TXT em UTF-8, ou um ZIP com um único catálogo. Podes usar a lista completa ou apenas as linhas novas. O limite é de 512 KiB e 1000 túneis. O ficheiro é processado no computador.

Revê os novos serviços, as entradas repetidas e os conflitos. **Aplicar atualização** acrescenta apenas os novos túneis à lista pessoal do CSV em uso. O CSV base, as preferências SSH e as ligações abertas ficam intactos. Se não houver novidades, fecha a prévia. Para corrigir uma porta ocupada ou um destino diferente, revê a entrada manualmente.

### Catálogo privado sincronizado

A partir da versão 1.4.2, a interface local para Windows e macOS procura `catalogo.tnlx` nas contas do OneDrive disponíveis no computador. Procura na raiz da conta, em `TN-LX/Catalogos`, em `Catalogos` e nos atalhos de primeiro nível com o nome do proprietário seguido de ` - Catalogos`. Não percorre a árvore inteira. A pasta precisa de estar sincronizada no computador. Uma partilha visível apenas no navegador não aparece no TN-LX.

Se houver vários catálogos, escolhe a conta e a pasta pretendidas. Confere a impressão digital SHA-256 com o responsável por outro canal antes de confiar na chave. Abre **Ver alterações** e usa **Configurar e adicionar** para associar a pasta e importar os novos túneis. No primeiro arranque, o TN-LX cria o CSV base se necessário. Se os túneis já existirem, usa **Configurar catálogo**. Nenhuma ligação é iniciada.

Também podes abrir **Gestão**, procurar **Catálogo privado** e selecionar **Escolher pasta** ou **Escolher outra pasta**. A associação é específica do perfil e do CSV. O ficheiro é assinado, mas o seu conteúdo é legível. Mantém a pasta restrita a pessoas autorizadas.

A lista de túneis verifica o ficheiro ao abrir e a cada minuto. **Ver alterações** apresenta os novos serviços e conflitos. **Adicionar** grava apenas os novos na camada local. Os conflitos ficam por resolver. **Verificar agora** volta a analisar a versão, por exemplo após libertar uma porta. **Desligar sincronização** conserva os túneis importados. Se a pasta não estiver disponível, continua a usar a lista local. A sincronização depende do cliente OneDrive e das permissões da organização. Se não existir pasta sincronizada, usa a importação manual de CSV.

Para preparar uma versão no ambiente de desenvolvimento, usa `python -m tnlx.private_catalog lista.csv 1 pasta-de-saida`. Fornece pela entrada padrão uma chave Ed25519 privada de 32 bytes em base64 a partir de um cofre. Usa uma chave exclusiva por catálogo e aumenta o número inteiro a cada publicação. Guarda a chave fora da pasta sincronizada. Distribui apenas `catalogo.tnlx` pela pasta privada e confirma a impressão digital por outro canal. A assinatura protege a integridade e a origem. A aplicação recusa versões antigas ou reutilizadas com outro conteúdo.

## Assistentes e MCP

O **Model Context Protocol (MCP)** permite que um cliente de IA consulte o TN-LX e execute operações através de ferramentas locais. O modelo interpreta o pedido, o cliente inicia o servidor por `stdio` e o TN-LX executa a ferramenta. A interface funciona também sem uma LLM.

### Ligar o cliente

1. Abre o TN-LX normalmente e confirma que o catálogo está correto.
2. Na pasta **Assistentes** do ZIP, abre `Preparar MCP Windows.cmd` ou `Preparar MCP Mac.command`.
3. O terminal indica onde ficaram os exemplos com os caminhos do teu computador. Integra a entrada `tnlx` no ficheiro do cliente, preservando as outras entradas.
4. Reinicia o cliente e confirma que o servidor `tnlx` está disponível. Começa por pedir `setup_status` sem listar aliases.
5. Mantém a interface aberta. As alterações aparecem na atualização seguinte ou ao clicar em **Recarregar**.

| Cliente | Exemplo gerado | Entrada |
| --- | --- | --- |
| Claude Code e Cursor | `mcp.json` | `mcpServers.tnlx` |
| VS Code | `vscode.json` | `servers.tnlx` |
| Clientes com configuração TOML | `mcp.toml` | `[mcp_servers.tnlx]` |

<details>
<summary><strong>Configurar manualmente ou validar o servidor</strong></summary>

Com o ambiente Python do [guia de desenvolvimento](#desenvolvimento) ativo e o pacote instalado com a opção `mcp`, o executável `tnlx-mcp` fica disponível. Se o cliente não herdar o ambiente, usa o caminho absoluto do executável em `command`.

```json
{
  "mcpServers": {
    "tnlx": {
      "command": "tnlx-mcp",
      "args": [],
      "env": {
        "TNLX_MCP_BLOCK_GROUPS": "PRE,PROD"
      }
    }
  }
}
```

Para gerar a configuração com o executável Python e a localização do pacote, executa estes comandos a partir da raiz do projeto depois de compilar. Podes trocar `json` por `vscode` ou `toml`.

```sh
python desktop/dist/tnlx-local.pyz --mcp-config json
python desktop/dist/tnlx-local.pyz --mcp-check
```

O segundo comando inicia um cliente temporário, verifica as ferramentas e consulta o perfil. Para selecionar outro perfil, acrescenta `--profile` seguido do caminho da pasta a ambos os comandos. Nunca publiques os exemplos gerados com os teus caminhos pessoais.

</details>

### Exemplos de pedidos

> Consulta o estado do TN-LX e diz-me se falta configurar o SSH. Não alteres ficheiros nem abras ligações.

> Mostra os túneis de LAB e identifica quem está a usar a porta 15432.

> Prepara a alteração da porta de LAB/API para 18081. Mostra o que vai mudar e espera pela minha confirmação antes de aplicar.

> Liga apenas LAB/API depois de eu confirmar. Verifica a porta TCP e explica como abrir o serviço no navegador.

<details>
<summary><strong>Referência das 17 ferramentas MCP</strong></summary>

| Finalidade | Ferramentas | Comportamento |
| --- | --- | --- |
| Preparação | `setup_status`, `config_get` | Consultam o perfil. A listagem de aliases é opcional. |
| Inventário | `tunnels_list`, `tunnels_status`, `tunnel_which` | Listam serviços, estado e correspondência de portas. |
| Diagnóstico | `tunnel_check`, `tunnels_doctor` | Podem efetuar testes de rede ou de autenticação SSH. |
| Configuração | `config_prepare`, `tunnels_prepare` | Preparam uma alteração do perfil ou catálogo para revisão. |
| Decisão | `config_apply`, `config_cancel` | Aplicam ou descartam a última proposta. A prévia expira em cinco minutos. |
| Sessões | `tunnel_up`, `tunnel_down` | Iniciam ou terminam túneis. Um grupo sem serviço pode afetar várias ligações. |
| Edição direta | `tunnel_add`, `tunnel_remove`, `tunnels_pull` | Alteram o catálogo ou sincronizam o CSV sem a fase de prévia. |
| Validação | `apex_lint` | Valida ficheiros JSON de configuração suportados. |

</details>

> [!WARNING]
> Ativa pedidos de aprovação no cliente para operações que alterem ficheiros ou ligações. O próprio cliente pode fornecer a confirmação de `config_apply`. Por defeito, nenhum grupo está bloqueado. `TNLX_MCP_BLOCK_GROUPS` restringe operações MCP nos grupos indicados e não substitui as permissões no servidor SSH. Embora o MCP funcione localmente, o cliente de IA pode enviar resultados, incluindo destinos e nomes de serviços, ao fornecedor do modelo. Usa apenas clientes autorizados para esses dados.

## Linha de comandos

Com a [CLI instalada](#desenvolvimento), podes usar o mesmo catálogo nos teus scripts. Os comandos seguintes assumem que o ficheiro por omissão da CLI contém os nomes do exemplo. Para usar o mesmo CSV que selecionaste na interface, acrescenta `-f` e o caminho do ficheiro a cada comando.

```sh
tnlx list -g LAB
tnlx status --json
tnlx which 15432
tnlx up LAB/API
tnlx check LAB/API
tnlx down LAB/API
```

Usa `tnlx --help` para consultar todas as operações e `tnlx status -f caminho/para/equipa.csv` para selecionar outro catálogo. Os comandos `up` e `down` afetam o grupo inteiro se omitires o serviço.

## Arquitetura

![React](https://img.shields.io/badge/React-19-172554?style=flat-square&logo=react)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178c6?style=flat-square&logo=typescript&logoColor=white)
![Tauri](https://img.shields.io/badge/Tauri-2-155e75?style=flat-square&logo=tauri)
![Rust](https://img.shields.io/badge/Rust-native-334155?style=flat-square&logo=rust)
![Python](https://img.shields.io/badge/Python-3.10%2B-1d4ed8?style=flat-square&logo=python&logoColor=white)
![OpenSSH](https://img.shields.io/badge/OpenSSH-SSH-0f766e?style=flat-square)

```mermaid
flowchart TB
    Web["React no navegador"] -->|HTTP local autenticado| Local["Servidor local Python"]
    Native["React no desktop"] -->|IPC| Rust["Tauri 2 e Rust"]
    Rust -->|stdio| Engine["Motor Python"]
    Local --> Engine
    Client["Cliente de IA"] -->|MCP por stdio| MCP["Servidor MCP"]
    MCP --> CLI["CLI e operações de configuração"]
    CLI --> Core["Gestão de sessões e catálogo"]
    Engine --> Core
    Core --> Profile["Perfil local e CSV"]
    Core --> SSH["OpenSSH"]
    SSH --> Jump["Servidor de passagem"]
    Jump --> Service["Serviço de destino"]
```

O pacote portátil serve a interface em `127.0.0.1` numa porta aleatória. O [servidor local](src/tnlx/desktop_local.py) valida o endereço, a origem e o token de sessão. O desktop nativo comunica com o [processo auxiliar](desktop/src-tauri/src/engine.rs) através do Tauri.

A interface e o MCP podem correr em processos diferentes. O [gestor de sessões](src/tnlx/sessions.py) coordena o acesso por porta e verifica se o processo SSH pertence à sessão antes de o terminar. O estado **Externo** indica que o TN-LX não conseguiu confirmar essa propriedade.

## Atualizações

Ao abrir um pacote portátil para Windows ou Mac, o [atualizador](src/tnlx/updates.py) procura uma versão mais recente no GitHub. Verifica a assinatura Ed25519 do manifesto e o SHA-256 do programa antes de o ativar. A consulta de atualização não envia o catálogo. A atualização cobre a interface e o motor Python.

Na versão 1.4.3, a sessão portátil verifica as atualizações a cada 15 minutos. Ao regressares à janela, verifica novamente se já passaram pelo menos cinco minutos desde a última consulta. Em **Gestão**, expande **Aplicação TN-LX** para ver os horários da última e da próxima verificação ou escolher **Verificar versão**. Quando o pacote estiver descarregado e validado, escolhe **Atualizar agora** e confirma o reinício. Se escolheres **Mais tarde**, o botão **Update** permanece ao lado da versão na barra lateral expandida. O aviso indica os túneis ativos do catálogo. O reinício abre uma nova sessão no navegador. Se preferires adiar, o lançador aplica a atualização na próxima abertura. O catálogo privado continua a ser atualizado separadamente em **Gestão**.

| Situação | Como proceder |
| --- | --- |
| Versão anterior à 1.3.0 | Fecha a sessão, extrai o novo ZIP numa pasta diferente e usa o novo lançador. Mantém a pasta do perfil existente. |
| Sem Internet | A aplicação usa a última versão válida disponível localmente. |
| Arranque sem consulta ao GitHub | Define a variável de ambiente `TNLX_UPDATES=offline` antes de abrir. |
| Recuperar a versão incluída no ZIP | Define `TNLX_UPDATES=original` e volta a abrir. Remove a variável para retomar as atualizações. |
| Mudança de Python ou dos lançadores | Descarrega um novo ZIP. Se o cliente MCP apontar para a instalação antiga, volta a preparar a entrada e reinicia o cliente. |

## Resolver problemas

| O que aparece | O que verificar |
| --- | --- |
| **Conflito** | Consulta `tnlx which PORTA`. Se a porta estiver ocupada, usa **Resolver** e revê a alternativa proposta. |
| **Externo** | Confirma em que aplicação abriste a ligação. Gere-a a partir dessa aplicação. |
| **Autenticação recusada** | Confirma o utilizador, o bastião, a chave selecionada e o estado do agente. |
| **Ativo**, mas sem resposta | Verifica a porta com `tnlx check GRUPO/SERVIÇO`. Uma ligação TCP bem-sucedida não valida o protocolo nem as credenciais do serviço. |
| **Sessão inválida** | Volta a abrir pelo lançador. Cada sessão tem um endereço privado diferente. |
| Catálogos diferentes no MCP e no navegador | Confirma a pasta do perfil, o CSV de arranque e o caminho registado no cliente. Depois, reinicia o servidor MCP. |

## Desenvolvimento

<details>
<summary><strong>Compilar a interface e instalar a CLI e o MCP</strong></summary>

Usa Python 3.10 ou superior, Node.js 22.13 ou superior, npm e OpenSSH. Os diálogos locais podem precisar de Tk. Em Linux, instala também `python3-tk`. Abre o terminal na raiz do projeto.

**Windows com PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS ou Linux**

```sh
python3 -m venv .venv
. .venv/bin/activate
```

**Com o ambiente ativo em qualquer sistema**

```sh
python -m pip install -e ".[mcp,dev,web]" cryptography httpx
npm --prefix desktop ci
npm --prefix desktop run build
python desktop/build_local.py
python desktop/dist/tnlx-local.pyz
```

Se já tens o ficheiro `tnlx-local.pyz` e só precisas da interface, instala `psutil` e `cryptography` no ambiente virtual e executa `python tnlx-local.pyz`. Para gerar um pacote instalável Python, acrescenta `--wheel` ao comando de compilação.

</details>

<details>
<summary><strong>Executar testes e compilar o desktop nativo</strong></summary>

```sh
python -m pytest -q
npm --prefix desktop test -- --run
```

Para a aplicação nativa, prepara Rust e os [pré-requisitos Tauri](https://v2.tauri.app/start/prerequisites/). Com o ambiente virtual ativo, executa os comandos seguintes.

```sh
python -m pip install -e ".[build]"
npm --prefix desktop run engine
npm --prefix desktop run tauri build
```

</details>

<details>
<summary><strong>Publicar atualizações portáteis assinadas</strong></summary>

Depois dos testes, confirma que as versões do projeto coincidem e compila a interface com `npm --prefix desktop run build`. O responsável pela distribuição executa `python desktop/build_local.py --sign` com a chave Ed25519 em base64 fornecida pela entrada padrão protegida. A chave privada fica fora do projeto.

Publica `tnlx-local.pyz` e `tnlx.sig` juntos na versão estável com a etiqueta `v` seguida da versão do pacote. Para uma instalação nova, anexa também os dois ZIPs portáteis. Confirma que os pacotes públicos não contêm catálogos, perfis pessoais ou credenciais.

</details>

---

Mantido por [João Silva](https://github.com/joaomarcosjmos) · [Licença MIT](LICENSE) · [Comunicar um problema](https://github.com/joaomarcosjmos/tnlx/issues)

Ao reportar um problema, indica o sistema operativo, a versão e os passos para reproduzir o erro. Remove dados de ligação, caminhos pessoais, tokens e segredos.
