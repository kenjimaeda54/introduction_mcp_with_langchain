# introduction-mcp-langchain

Projeto introdutório de **MCP (Model Context Protocol)** com **LangChain**. O objetivo é demonstrar, na prática, como expor ferramentas (`tools`) em servidores MCP e como um cliente LangChain/LangGraph as consome — com atenção especial aos dois transports usados aqui: **stdio** e **SSE**.

## Estrutura

```
.
├── main.py                     # ponto de entrada do projeto
├── server/
│   ├── math_server.py          # servidor MCP via stdio (add, multiply)
│   └── metrology.server.py     # servidor MCP via SSE (get_metrology)
├── pyproject.toml              # dependências e metadados
├── .env.example                # modelo de variáveis de ambiente (versionado, sem chaves reais)
└── .env                        # chaves de API (não versionar)
```

### Servidores

| Servidor | Transport | Ferramentas |
| --- | --- | --- |
| `server/math_server.py` | `stdio` | `add`, `multiply` |
| `server/metrology.server.py` | `sse` | `get_metrology` |

Cada servidor é uma instância de `FastMCP` com ferramentas registradas via `@mcp.tool()`. O transport é definido no `mcp.run(transport=...)` no final de cada arquivo.

## Instalação

O projeto usa [uv](https://docs.astral.sh/uv/) e Python >= 3.15.

```bash
uv sync
```

Copie o modelo e preencha com suas chaves (o `.env` está no `.gitignore` — **não commite suas chaves**):

```bash
cp .env.example .env
```

Variáveis usadas pelo projeto:

| Variável | Onde é usada | Para que serve |
| --- | --- | --- |
| `OPEN_ROUTER_API_KEY` | `main.py` | Chave do OpenRouter, passada ao `ChatOpenRouter` (modelo `z-ai/glm-5.3-flash`). |
| `LANGSMITH_API_KEY` | (opcional) | Chave de tracing/observabilidade do LangSmith. |
| `LANGCHAIN_TRACING_V2` | (opcional) | `true`/`false` — liga o tracing v2. |
| `LANGCHAIN_ENDPOINT` | (opcional) | Endpoint da API do LangSmith. |
| `LANGCHAIN_PROJECT` | (opcional) | Nome do projeto onde os traces são agrupados. |

> ⚠️ O código lê a variável como `OPEN_ROUTER_API_KEY` (com `OPEN_`). Se você reutilizar um `.env` de outro projeto onde ela se chama só `API_KEY_MODEL`, renomeie — caso contrário o `ChatOpenRouter` recebe string vazia.

## Executando

Servidor `stdio` — não escuta porta alguma; é um processo filho que se comunica pela própria terminal:

```bash
python server/math_server.py
```

Servidor `sse` — sobe um servidor HTTP que deve estar rodando antes do cliente se conectar:

```bash
python server/metrology.server.py
```

> O nome `metrology.server.py` (com ponto) foi mantido como está; para executá-lo use `python server/metrology.server.py` (o arquivo é rodado direto, não importado como pacote).

Cliente — `main.py` inicia o servidor `math_server.py` como subprocesso automaticamente, então **não** precisa rodar o servidor na mão:

```bash
uv run python main.py
```

> Se usar o Python do `.venv` direto, o comando equivalente é:
> `uv run /Volumes/SSD/documents/introduction_mcp_langchain/.venv/bin/python /Volumes/SSD/documents/introduction_mcp_langchain/main.py`
> O resultado esperado é a resposta final do agente (algo como `12`) impressa no terminal.

### Consumindo as ferramentas com LangChain

Com `langchain-mcp-adapters`, o cliente inicia o servidor `stdio` como subprocesso e conecta ao servidor `sse` pela URL:

```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient({
    "math": {
        "transport": "stdio",
        "command": "python",
        "args": ["server/math_server.py"],
    },
    "metrology": {
        "transport": "sse",
        "url": "http://localhost:8000/sse",
    },
})

tools = await client.get_tools()
```

Ajuste a URL/porta do servidor SSE conforme a configuração do `FastMCP`.

## O `main.py` linha a linha

O cliente deste projeto usa o caminho **stdio + sessão explícita** (não o `MultiServerMCPClient` mostrado acima, que serve apenas de exemplo de uso geral). Fluxo:

1. `load_dotenv()` lê o `.env` e `APIKEY_OPENROUTER` é passada ao `ChatOpenRouter` (modelo `z-ai/glm-5.3-flash`).
2. `StdioServerParameters` descreve **como iniciar o servidor**: `command="python"` + o caminho de `math_server.py`. O cliente sobe esse processo como filho.
3. `stdio_client(...)` abre os pipes (`read`, `write`) de comunicação com o subprocesso — ver explicação do `as` e da ordem da tupla abaixo.
4. `ClientSession(...)` + `await session.initialize()` fazem o handshake MCP (troca de capacidades, versão do protocolo).
5. `load_mcp_tools(session)` descobre as ferramentas do servidor (`add`, `multiply`) e devolve `StructuredTool`s do LangChain.
6. `create_agent(model=llm, tools=tools)` monta o grafo LangGraph (modelo + nó de ferramentas).
7. `await agent.ainvoke(...)` executa o agente com a pergunta e `print` mostra a última mensagem.

### O que é esse `as (read, write)` e por que a ordem importa

```python
async with stdio_client(stdio_server_parameters) as (read, write):
```

- **`async with`** é um *context manager* assíncrono: ele prepara o recurso na entrada do bloco e **garante a limpeza na saída**, mesmo se der erro. Aqui ele sobe o subprocesso, abre os pipes e, quando o bloco termina, fecha as conexões e encerra o processo filho — você não precisa chamar `.close()` manualmente.
- **`as (read, write)`** é a *desempacotação* do valor que o `stdio_client` devolve ao entrar no bloco. Ele retorna uma **tupla de dois streams**: `(read_stream, write_stream)`. O nome `as` apenas "pega" esse valor e dá os nomes locais `read` e `write` para usar dentro do bloco. É o mesmo mecanismo de `with open(...) as f`, só que assíncrono.

**Por que a ordem importa:** a tupla é posicional — o `stdio_client` sempre devolve o stream de **leitura primeiro** e o de **escrita segundo**. Se você trocar para `as (write, read)`, os nomes ficam invertidos e o `ClientSession` tentará ler do stream de escrita e escrever no de leitura, quebrando a comunicação com erros de stream fechado/Inválido. Ou seja: não é qualquer nome, é a **posição** que define qual stream é qual. Convenção: `read` = o que o servidor te envia; `write` = o que você envia ao servidor.

> Dica: o mesmo vale para `async with ClientSession(...) as session` — o `as session` nomeia a sessão já inicializada (após `await session.initialize()`) para ser usada no restante do bloco.

### Por que `ainvoke` e não `invoke` — armadilha já encontrada

Este ponto já causou um erro neste projeto e é fácil de cair de novo:

```
NotImplementedError: StructuredTool does not support sync invocation.
```

- `load_mcp_tools` devolve ferramentas **assíncronas**: elas chamam o servidor via `await session.call_tool(...)`.
- `agent.invoke()` (sync) executa as ferramentas num **pool de threads** e chama `tool.invoke()` → `_run()`. Essa versão síncrona **não existe** em ferramentas MCP, daí o `NotImplementedError`.
- `agent.ainvoke()` (async) chama `tool.ainvoke()` → `_arun()`, que é o caminho suportado. Como todo o `main()` já é `async` (stdio, sessão, load), basta manter o fluxo assíncrono até o fim.

**Regra para consulta futura:** sempre que as ferramentas vierem de MCP (`load_mcp_tools` / `get_tools`), use `await agent.ainvoke(...)`. Use `invoke()` apenas se as ferramentas forem funções Python puras e síncronas.

### Sobre o caminho absoluto em `StdioServerParameters`

O `args` em `main.py` usa o caminho completo (`/Volumes/SSD/documents/introduction_mcp_langchain/server/math_server.py`). Isso funciona de qualquer diretório, mas prende o projeto a esta máquina. Equivalente relativo, se executado a partir da raiz do repo:

```python
args=["server/math_server.py"],
```

> A linha de pergunta (`"What is the sum of 5 and 7?"`) é só um **teste fixo** do professor — troque pelo texto que quiser para experimentar outras perguntas.

## Os transports MCP usados neste projeto

O transport define **como as mensagens JSON-RPC chegam ao servidor**, não o que o servidor faz. Aqui usamos dois modelos bem diferentes.

### stdio (`server/math_server.py`)

O cliente lança o servidor como **processo filho** e conversa com ele por `stdin`/`stdout`. Cada mensagem JSON-RPC é uma linha, delimitada por `\n`, sem quebras internas.

**Vantagens**
- Zero rede: sem portas, sockets, firewall ou certificados.
- O ciclo de vida é gerenciado pelo cliente: ele inicia e encerra o processo; não há servidor para manter rodando.
- Baixíssima latência e overhead — comunicação local via pipes.
- Natural para ferramentas locais (arquivos, shell, cálculo) e para distribuir junto com o cliente.
- Cada cliente ganha sua própria instância isolada do servidor.

**Desvantagens**
- Só funciona na mesma máquina (não há como um cliente remoto alcançá-lo).
- Não suporta múltiplos clientes simultâneos: o processo é 1:1 com quem o iniciou.
- Não há autenticação, autorização nem TLS — a segurança é a do próprio processo/sistema de arquivos.
- Escalar verticalmente custa caro: cada cliente = um processo Python.
- `stdout` é exclusivo do protocolo: qualquer `print()` acidental corrompe o canal (use `stderr` para logs).

**Quando usar:** ferramentas locais, scripts e utilitários, execução ephemeral, testes, CLI, desktop apps e qualquer cenário em que cliente e servidor estejam na mesma máquina. É o padrão para servidores MCP locais e geralmente a escolha mais simples.

### SSE (`server/metrology.server.py`)

O servidor roda como **processo separado e durável**, expondo um endpoint HTTP. A conexão é estabelecida pelo cliente via `GET /sse` (canal de eventos, servidor → cliente) e as mensagens do cliente voltam por `POST` em um endpoint separado.

**Vantagens**
- Funciona entre máquinas: cliente e servidor podem estar em hosts, containers ou regiões diferentes.
- Um servidor atende **vários clientes** ao mesmo tempo, com estado de sessão por conexão.
- Integra com a infraestrutura HTTP existente: proxy reverso, load balancer, observabilidade.
- Permite autenticação/autorização padrão da web (API key, OAuth, headers, TLS).
- O servidor tem vida independente do cliente — pode ser reiniciado, escalado e atualizado sem afetar quem o consome.

**Desvantagens**
- Exige servidor HTTP, porta, configuração de rede e, em produção, TLS.
- Mais latência e mais partes móveis que stdio (conexão, sessão, reconexão, proxy).
- Duas vias de comunicação (GET + POST) tornam o protocolo e o firewall mais complicados.
- Conexões SSE de longa duração sofrem com proxies e timeouts mal configurados.
- **O transport HTTP+SSE clássico foi deprecado pela especificação MCP** em favor do **Streamable HTTP**; continua funcionando (e está neste projeto) para compatibilidade com clientes antigos, mas **não vale a pena para servidores novos** — use Streamable HTTP.

**Quando usar:** servir ferramentas pela rede a múltiplos clientes, integrações SaaS/remotas, serviços que precisam de auth e escala. Neste projeto ele ilustra justamente esse caso — e serve de aviso: para código novo, prefira `transport="streamable-http"` e/ou `StreamableHttpConnection`.

## Diferenças além de "um usa rede, outro não"

| Dimensão | stdio | SSE |
| --- | --- | --- |
| Processo | Filho do cliente, criado sob demanda | Processo independente, roda continuamente |
| Relação | 1 cliente : 1 servidor | N clientes : 1 servidor |
| Dono do ciclo de vida | O cliente | O operador/orquestrador do serviço |
| Enquadramento | JSON-RPC linha a linha em `stdin`/`stdout` | Eventos `text/event-stream` + POST separado |
| Endereçamento | Nenhum (pipe local) | URL/endpoint HTTP |
| Sessão | Implícita, igual à vida do processo | Explícita, por conexão, com reconexão |
| Auth / TLS | Nenhum | Headers, API key, OAuth, HTTPS |
| Escala | Limitada por processos locais | Load balancer, múltiplas réplicas |
| Falha típica | `print()` sujar `stdout`, processo órfão | Proxy cortando conexão longa, timeout, CORS |
| Melhor caso | Ferramenta local, simples, rápida | Serviço remoto, multi-cliente, produção |

**Regra prática:** se a ferramenta roda na mesma máquina do agente, use **stdio** — é a opção mais simples e robusta. Se precisa sair da máquina, atender vários clientes ou exigir autenticação, use HTTP (hoje, **Streamable HTTP**; SSE apenas por compatibilidade, como o exemplo deste repositório).

## Dependências

- `langchain-mcp-adapters` — adaptador que conecta servidores MCP e devolve ferramentas LangChain.
- `langgraph` — orquestração do agente.
- `langchain-openrouter` — modelo LLM via OpenRouter.
- `python-dotenv` — carregamento do `.env`.
