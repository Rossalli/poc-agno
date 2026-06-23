# Especificação Técnica — API REST de Gerenciamento de Tarefas (MVP v1)

> **Constituição:** 1.0.0 · **História de Usuário:** US-01 · **Épico:** Gerenciamento Pessoal de Tarefas · **Status:** Pronta para Desenvolvimento
> **Escopo:** Tradução técnica dos requisitos RF-001 a RF-008 da Especificação de Negócio, em conformidade estrita com as restrições da Constituição (Art. I, II, III, V, XI, XII).

---

## 1. Visão Geral da Arquitetura (Architecture Overview)

### 1.1 Descrição do diagrama

Arquitetura em camadas (layered), monolito de processo único, sem dependências externas de persistência:

```
                    ┌──────────────────────────────────────────────┐
   Cliente HTTP     │              Processo Uvicorn                 │
  (script/serviço)  │              (--workers 1, A-01/Art. XII)     │
        │           │                                              │
        ▼           │  ┌────────────────────────────────────────┐  │
   HTTP/JSON ───────┼─▶│  Camada de API (FastAPI Router)         │  │
        ▲           │  │  - Roteamento, validação Pydantic       │  │
        │           │  │  - Serialização de respostas            │  │
        │           │  │  - Exception handlers (RF-007)          │  │
   resposta JSON    │  └───────────────────┬────────────────────┘  │
   201/200/204/     │                      │ (depende da abstração) │
   404/422/500      │                      ▼                        │
        │           │  ┌────────────────────────────────────────┐  │
        │           │  │  Camada de Serviço / Domínio            │  │
        │           │  │  - Regras: criação, conclusão idempot.  │  │
        │           │  │  - Geração de id (uuid4) e data_criacao │  │
        │           │  └───────────────────┬────────────────────┘  │
        │           │                      │ TarefaRepository (Art. II)│
        │           │                      ▼ (interface/Protocol)   │
        │           │  ┌────────────────────────────────────────┐  │
        └───────────┤  │  InMemoryTarefaRepository               │  │
                    │  │  - Estado: dict[str, Tarefa] (Art. I)   │  │
                    │  └────────────────────────────────────────┘  │
                    └──────────────────────────────────────────────┘
```

### 1.2 Lista de componentes

| Componente | Responsabilidade | RF/Restrição atendidos |
|-----------|------------------|------------------------|
| **API Layer (`routers/tarefas.py`)** | Define rotas, valida entrada/saída via schemas Pydantic, traduz resultados de domínio em status HTTP. | RF-001 a RF-006 |
| **Schemas Pydantic (`schemas.py`)** | `TarefaCreate`, `TarefaResponse`, enum `StatusTarefa`. Validação de `titulo` não vazio e `status` válido. | RF-001, RF-002, RF-006 |
| **Service / Domínio (`service.py`)** | Lógica de negócio: geração de `id`/`data_criacao`, transição idempotente de conclusão, regras de não-existência. | RF-001, RF-003, RF-005 |
| **`TarefaRepository` (Protocol/ABC)** | Interface abstrata de acesso a dados; desacopla domínio do armazenamento concreto. | RF-008 / Art. II |
| **`InMemoryTarefaRepository`** | Implementação concreta sobre `dict[str, Tarefa]`. Única fonte de armazenamento. | Art. I |
| **Exception Handlers (`error_handlers.py`)** | Handlers globais que padronizam erros 404/422/500 sem stack trace. | RF-007 |
| **App Bootstrap (`main.py`)** | Instancia FastAPI, injeta repositório via dependência, configura metadados OpenAPI (efemeridade). | SM-04, Art. XI |
| **Suíte de Testes (`tests/`)** | pytest + `TestClient`, fixtures de reset de estado por teste. | SM-02, SM-03, A-06 |

### 1.3 Resumo do fluxo de dados

1. Cliente envia requisição HTTP/JSON → **API Layer**.
2. FastAPI valida path/query/body via Pydantic; falha de schema → `422` automático (RF-006).
3. API Layer chama o **Service**, que opera exclusivamente através da abstração `TarefaRepository` (RF-008/Art. II).
4. `InMemoryTarefaRepository` lê/escreve no `dict` em memória (Art. I), seguro sob worker único (Art. XII, A-01).
5. Service retorna entidade/sinal de domínio → API Layer serializa em `TarefaResponse` e mapeia o status HTTP.
6. Qualquer exceção é capturada por handler global → corpo de erro genérico sem stack trace (RF-007).

### 1.4 Injeção de dependência (decisão de design)

A instância de `InMemoryTarefaRepository` é criada uma única vez no `main.py` (singleton de processo, coerente com Art. XII) e fornecida aos endpoints via `Depends(get_repository)`. Isso permite, em testes, sobrescrever a dependência (`app.dependency_overrides`) com um repositório limpo por teste (SM-03, A-06), e habilita a futura troca por backend compartilhado (A-07) sem alterar endpoints.

---

## 2. Modelos de Dados (Data Models)

### 2.1 Entidade `Tarefa` (modelo de domínio / armazenamento)

| Campo | Tipo | Restrições | Descrição |
|-------|------|------------|-----------|
| `id` | `str` (UUID v4) | Gerado automaticamente via `uuid.uuid4()`; imutável; nunca sequencial; chave do `dict` | Identificador único da tarefa (A-05). |
| `titulo` | `str` | Obrigatório; `min_length=1` após `strip()`; não vazio/só espaços | Título da tarefa. |
| `descricao` | `str \| None` | Opcional; default `None` | Descrição livre da tarefa. |
| `status` | `StatusTarefa` (enum) | Valores: `"pendente"`, `"concluída"`; default `"pendente"` na criação | Estado de ciclo de vida da tarefa. |
| `data_criacao` | `datetime` (ISO 8601, UTC) | Gerado automaticamente; sempre UTC; serializado com sufixo `Z` | Timestamp de criação (A-05; cliente faz conversão de fuso). |

### 2.2 Enum `StatusTarefa`

| Valor | Significado |
|-------|-------------|
| `pendente` | Tarefa criada, ainda não concluída (estado inicial). |
| `concluída` | Tarefa marcada como concluída (terminal nesta versão). |

> Qualquer outro valor em entrada → `422` (RF-006, CA-06.2, EC-004).

### 2.3 Schema de entrada `TarefaCreate` (corpo de `POST /tarefas`)

| Campo | Tipo | Restrições | Descrição |
|-------|------|------------|-----------|
| `titulo` | `str` | Obrigatório; `min_length=1`; validator que rejeita string só de espaços | Título informado pelo cliente (RF-001, EC-003). |
| `descricao` | `str \| None` | Opcional; default `None` | Descrição informada (RF-001, EC-010). |

> `id`, `status` e `data_criacao` **não** são aceitos no corpo de criação (gerados pelo servidor).

### 2.4 Schema de saída `TarefaResponse`

| Campo | Tipo | Exemplo | Descrição |
|-------|------|---------|-----------|
| `id` | `str` | `"a1b2c3d4-..."` | UUID v4 como string. |
| `titulo` | `str` | `"Comprar pão"` | Título. |
| `descricao` | `str \| None` | `null` | Descrição ou `null`. |
| `status` | `str` (enum) | `"pendente"` | Estado atual. |
| `data_criacao` | `str` (ISO 8601) | `"2026-06-19T14:32:00Z"` | UTC com sufixo `Z`. |

### 2.5 Modelo de armazenamento

Estrutura em memória: `dict[str, Tarefa]`, onde a chave é `id`. Justificativa: acesso O(1) para conclusão/remoção por `id` (RF-003, RF-004) e iteração simples para listagem com filtro (RF-002). Em conformidade com Art. I (sem DB/ORM/cache externo).

---

## 3. Contratos de API (API Contracts)

> **AuthN/AuthZ em todos os endpoints:** Nenhum (single-tenant, sem autenticação — A-03, EC-011). Conforme escopo. **Nenhum endpoint expõe stack trace (RF-007).**

### 3.1 `POST /tarefas` — Criar tarefa (RF-001)

| Item | Detalhe |
|------|---------|
| **Método / Path** | `POST /tarefas` |
| **Auth** | Nenhuma |
| **Request body** | `TarefaCreate` → `{ "titulo": "string", "descricao": "string|null" }` |
| **Resposta sucesso** | `201 Created` + `TarefaResponse` (com `id`, `status="pendente"`, `data_criacao` UTC `Z`) |
| **Erros** | `422` — `titulo` ausente/vazio/só espaços ou body inválido (CA-06.1, EC-003); `500` — erro interno genérico (RF-007, EC-012) |
| **CAs cobertos** | CA-01.1, CA-01.2, CA-06.1, EC-003, EC-010 |

### 3.2 `GET /tarefas` — Listar tarefas (RF-002)

| Item | Detalhe |
|------|---------|
| **Método / Path** | `GET /tarefas?status={pendente\|concluída}` |
| **Auth** | Nenhuma |
| **Query param** | `status` (opcional), tipado como enum `StatusTarefa` |
| **Resposta sucesso** | `200 OK` + `list[TarefaResponse]` (lista vazia `[]` quando não há correspondência) |
| **Erros** | `422` — valor de `status` inválido (CA-06.2, EC-004); `500` — erro interno (RF-007) |
| **CAs cobertos** | CA-02.1, CA-02.2, CA-06.2, EC-001 (lista vazia), EC-002, EC-004 |

> **EC-001/EC-002:** estado vazio ou filtro sem correspondência retorna `200 OK` com `[]`, **nunca** `404`.

### 3.3 `POST /tarefas/{id}/concluir` — Concluir tarefa (RF-003)

| Item | Detalhe |
|------|---------|
| **Método / Path** | `POST /tarefas/{id}/concluir` |
| **Auth** | Nenhuma |
| **Path param** | `id` (UUID; validado como `UUID` no path) |
| **Request body** | Nenhum |
| **Resposta sucesso** | `200 OK` + `TarefaResponse` com `status="concluída"` |
| **Idempotência** | Tarefa já concluída → `200 OK` sem efeitos colaterais (CA-03.2, EC-007) |
| **Erros** | `404` — `id` inexistente (CA-05.1, EC-005); `422` — `id` com formato não-UUID (EC-006); `500` — erro interno (RF-007) |
| **CAs cobertos** | CA-03.1, CA-03.2, CA-05.1, EC-005, EC-006, EC-007 |

### 3.4 `DELETE /tarefas/{id}` — Remover tarefa (RF-004)

| Item | Detalhe |
|------|---------|
| **Método / Path** | `DELETE /tarefas/{id}` |
| **Auth** | Nenhuma |
| **Path param** | `id` (UUID) |
| **Resposta sucesso** | `204 No Content` (corpo vazio) |
| **Erros** | `404` — `id` inexistente (CA-05.1, EC-005); `422` — `id` não-UUID (EC-006); `500` — erro interno (RF-007) |
| **CAs cobertos** | CA-04.1, CA-05.1, EC-005, EC-006 |

### 3.5 Decisão sobre `id` inválido (EC-006)

O path param `id` é tipado como `uuid.UUID` no FastAPI. Um valor não-UUID (ex.: `/tarefas/abc/concluir`) é rejeitado pela validação de path com `422`. Um UUID bem-formado mas inexistente retorna `404`. Em nenhum caso há stack trace (RF-007). Esta escolha é consistente com EC-006 ("`422` ou `404`, conforme validação de path").

### 3.6 Formato padrão de erro (RF-007)

Todos os erros retornam JSON genérico, sem detalhes internos:

```json
{ "detail": "Tarefa não encontrada" }          // 404
{ "detail": [ { "loc": [...], "msg": "...", "type": "..." } ] }  // 422 (Pydantic, sem stack)
{ "detail": "Erro interno do servidor" }        // 500 (handler genérico)
```

---

## 4. Stack Tecnológico (Tech Stack)

> Versões fixadas (pinned) conforme quality gate. Faixas compatíveis com Python 3.x e o ecossistema FastAPI/Pydantic v2.

| Camada | Tecnologia | Versão | Justificativa |
|--------|-----------|--------|---------------|
| Linguagem | Python | `3.12.x` | Exigido pela Constituição (Stack não-negociável); `uuid` e `datetime` na stdlib (A-05). |
| Framework Web | FastAPI | `0.115.x` | Exigido; geração automática de OpenAPI/Swagger (SM-04) e validação via Pydantic (RF-006). |
| Validação | Pydantic | `2.9.x` | Validação declarativa de `titulo`/`status` (RF-006); serialização de `datetime` em UTC. |
| Servidor ASGI | Uvicorn | `0.32.x` | Exigido; executado com `--workers 1` (Art. XII, A-01). |
| Persistência | Estrutura nativa em memória (`dict`) | stdlib | Art. I (sem DB/ORM/cache); por trás de `TarefaRepository` (Art. II). |
| Geração de ID | `uuid` (stdlib) | stdlib | UUID v4 string; sem dependência externa (A-05). |
| Testes | pytest | `8.3.x` | Suíte automatizada (SM-02); fixtures de reset de estado (SM-03, A-06). |
| Cliente de teste | Starlette `TestClient` (via FastAPI) | acompanha FastAPI | Testes de integração HTTP isolados (A-06). |
| Gerenciador de deps | pip + `requirements.txt` (versões pinadas) | — | Reprodutibilidade do ambiente (A-04). |

---

## 5. Requisitos Não-Funcionais (Non-Functional Requirements)

| Categoria | Requisito | Métrica | Método de medição |
|-----------|-----------|---------|-------------------|
| **Performance** | Operações em memória de baixa latência | p95 < 50 ms por requisição sob 200 req/s em worker único | Teste de carga local (ex.: `locust`/`hey`) contra `InMemoryTarefaRepository` |
| **Performance** | Busca por `id` eficiente | Acesso/conclusão/remoção em O(1) | Revisão de design + benchmark unitário do repositório |
| **Scalability** | Escala vertical apenas nesta versão; horizontal **fora de escopo** | Limite explícito: **1 worker** (`--workers 1`); multi-worker não suportado | Verificação de configuração de deploy + nota documentada (EC-008, A-01) |
| **Scalability** | Caminho de evolução sem refatorar endpoints | Troca de `TarefaRepository` por backend compartilhado sem alterar API Layer | Revisão de arquitetura: endpoints dependem só da interface (RF-008, A-07) |
| **Availability** | Disponibilidade durante execução do processo; dados efêmeros por design | Reinício do processo ⇒ 100% de perda de estado (esperado, não defeito) | Documentado em README + descrição OpenAPI (SM-05, Art. XI, EC-009) |
| **Security** | Sem exposição de detalhes internos | 0 stack traces / 0 detalhes de implementação em respostas 4xx/5xx | Teste automatizado que injeta erro e inspeciona corpo (CA-07.1, EC-012) |
| **Security** | Superfície mínima (sem authn nesta versão) | 0 endpoints com credenciais; acesso aberto single-tenant | Revisão de contrato de API (EC-011, A-03) |
| **Observability** | Documentação de API auto-gerada e revisada | OpenAPI/Swagger disponível em `/docs` e `/openapi.json`; revisão registrada | Inspeção manual + gate de revisão (SM-04) |
| **Observability** | Logs sem vazamento de dados/stack ao cliente | Stack traces apenas em logs do servidor, nunca no corpo da resposta | Revisão dos exception handlers (RF-007) |
| **Testability** | Isolamento total entre testes | 100% dos testes usam fixture de reset; suíte aprova em qualquer ordem | Execução com `pytest -p randomly` / ausência de estado compartilhado (SM-03, A-06) |
| **Cobertura** | Cobertura dos cenários de aceitação | 100% de CA-01 a CA-08 e EC-001 a EC-012 cobertos por testes | Mapeamento teste↔CA + relatório de cobertura (SM-01, SM-02) |

---

## 6. Considerações de Segurança (Security Considerations)

### 6.1 Autenticação (AuthN)
**Nenhuma nesta versão.** A API é single-tenant e de acesso aberto (A-03, EC-011). Não há identidade de usuário, credenciais ou tokens. Decisão de escopo do MVP; introdução de autenticação exige emenda formal à Constituição (A-07, Governança).

### 6.2 Autorização (AuthZ)
**Nenhuma nesta versão.** Não há papéis, permissões por recurso ou isolamento de dados por usuário (fora de escopo §7). Todos os consumidores têm acesso idêntico a todas as tarefas.

### 6.3 Criptografia
- **Em trânsito:** TLS é responsabilidade da camada de implantação (proxy reverso/terminação TLS à frente do Uvicorn). A aplicação não trata certificados nesta versão. Recomendação: expor apenas via HTTPS no ambiente de execução.
- **Em repouso:** Não aplicável — não há armazenamento persistente; dados residem apenas em memória volátil (Art. I, efemeridade Art. XI). Nenhum dado pessoal é processado (Contexto §6).

### 6.4 Gestão de segredos
**Nenhum segredo** (sem credenciais de DB, chaves de API ou tokens) é necessário nesta versão. Caso variáveis de ambiente venham a existir, não devem ser commitadas no repositório.

### 6.5 Proteção contra vazamento de informação (RF-007)
- Exception handlers globais para `HTTPException`, `RequestValidationError` e `Exception` genérica.
- Handler de `Exception` retorna `500` com corpo genérico `{ "detail": "Erro interno do servidor" }`; o stack trace é registrado apenas no log do servidor (EC-012, CA-07.1).
- `debug=False` na configuração do FastAPI/Uvicorn em produção, evitando páginas de erro detalhadas.

### 6.6 Validação de entrada como controle de segurança
A validação Pydantic (RF-006) atua como primeira barreira contra entradas malformadas: rejeita `titulo` vazio (EC-003), `status` inválido (EC-004) e `id` não-UUID (EC-006), reduzindo a superfície de erros não tratados.

### 6.7 Disponibilidade / robustez
Worker único (Art. XII) elimina inconsistência de estado entre processos (EC-008), mas constitui ponto único de falha — aceitável e documentado para o escopo do MVP (A-01).

---

## 7. Questões em Aberto (Open Questions)

| # | Questão | Owner | Prazo |
|---|---------|-------|-------|
| OQ-01 | A terminação TLS será feita por proxy reverso (nginx/traefik) ou diretamente no Uvicorn no ambiente alvo? | Time de Desenvolvimento / Infra | Antes do deploy de v1 |
| OQ-02 | Padronizar o corpo de erro `422` (manter o default do Pydantic vs. envelope customizado), garantindo ausência de stack trace em ambos os casos. | Time de Desenvolvimento | Durante implementação de RF-006/RF-007 |
| OQ-03 | Definir nível e destino de logging do servidor (stdout/arquivo) para os stack traces retidos internamente (RF-007). | Time de Desenvolvimento | Durante implementação de RF-007 |
| OQ-04 | Confirmar política de `descricao` vazia (`""`) — aceitar como string vazia ou normalizar para `null`? (Spec define obrigatoriedade só para `titulo`.) | Time de Desenvolvimento | Durante implementação de RF-001 |

> Nenhuma questão em aberto bloqueia o início do desenvolvimento; todas têm caminho de resolução dentro do escopo atual.

---

## Apêndice A — Validação de Rastreabilidade e Consistência

### A.1 Cada requisito de negócio mapeia para ≥1 componente (caminho de implementação viável)

| RF | Caminho de implementação técnico | Componente(s) |
|----|----------------------------------|---------------|
| **RF-001** | `POST /tarefas`; validação `TarefaCreate`; geração `uuid4`/`data_criacao` UTC; status inicial `pendente`; `201` | API Layer, Schemas, Service, Repository |
| **RF-002** | `GET /tarefas` com query enum `status`; iteração filtrada; `200` + lista (`[]` se vazio) | API Layer, Schemas, Repository |
| **RF-003** | `POST /tarefas/{id}/concluir`; transição idempotente; `200` | API Layer, Service, Repository |
| **RF-004** | `DELETE /tarefas/{id}`; remoção do `dict`; `204` | API Layer, Repository |
| **RF-005** | Verificação de existência por `id`