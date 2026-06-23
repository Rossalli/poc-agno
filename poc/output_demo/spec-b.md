# Especificação de Negócio — API REST de Gerenciamento de Tarefas (MVP v1)

> **Constituição:** 1.0.0 · **História de Usuário:** US-01 · **Épico:** Gerenciamento Pessoal de Tarefas · **Status:** Pronta para Desenvolvimento

---

## 1. Resumo

Esta especificação define o MVP (v1) de uma **API REST de Gerenciamento de Tarefas** que permite a consumidores programáticos (scripts, ferramentas, serviços) criar, consultar, concluir e remover tarefas via HTTP, sem interface gráfica. O objetivo é validar o fluxo essencial de gerenciamento de tarefas com persistência em memória, antes de investir em infraestrutura de persistência, multiusuário ou autenticação.

---

## 2. Objetivos

- **Habilitar** as quatro operações centrais sobre tarefas (criar, listar, concluir, remover) via HTTP, atingindo 100% de implementação de RF-001 a RF-004 (SM-01).
- **Garantir** cobertura de 100% dos cenários de critérios de aceitação (CA-01 a CA-04) por testes automatizados (SM-02).
- **Assegurar** que a suíte de testes utilize fixtures de reset de estado, eliminando dependência de ordem de execução entre testes (SM-03, A-06).
- **Gerar** documentação OpenAPI/Swagger automática e revisada (SM-04).
- **Documentar** explicitamente a efemeridade dos dados no README e na descrição OpenAPI/Swagger (SM-05, Art. XI).
- **Eliminar** a exposição de stack traces em respostas de erro (SM-06).
- **Desacoplar** a lógica de negócio do armazenamento concreto por meio da interface `TarefaRepository` (Art. II).

---

## 3. Papéis de Usuário

| Papel | Descrição | Permissões-Chave |
|-------|-----------|------------------|
| **Consumidor de API / Desenvolvedor** | Qualquer cliente (script, ferramenta ou serviço) que interage com a API por HTTP para gerenciar tarefas programaticamente, sem interface gráfica. Opera em contexto single-tenant (A-03). | Criar tarefa (RF-001), Listar tarefas com filtro opcional (RF-002), Concluir tarefa (RF-003), Remover tarefa (RF-004). Sem identidade, autenticação ou isolamento de dados nesta versão. |

> **Nota:** Esta versão é single-tenant. Não há conceito de identidade de usuário, autenticação ou isolamento de dados por usuário no escopo.

---

## 4. Requisitos Funcionais

| ID | Requisito | Prioridade | Origem |
|----|-----------|------------|--------|
| **RF-001** | O sistema **deve** criar uma nova tarefa via `POST /tarefas`. O corpo deve conter `titulo` (string obrigatória, não vazia) e `descricao` (string opcional ou `null`). O sistema gera automaticamente `id` (UUID v4 como string), `status` inicial `"pendente"` e `data_criacao` (ISO 8601, UTC, sufixo `Z`). Retorna `201 Created` com a tarefa criada. | Must | RF-01 |
| **RF-002** | O sistema **deve** listar tarefas via `GET /tarefas`, retornando `200 OK`. **Deve** aceitar o filtro opcional `?status=` com valores `"pendente"` ou `"concluída"`. Sem filtro, retorna todas as tarefas. Sem paginação (fora de escopo). | Must | RF-02 |
| **RF-003** | O sistema **deve** marcar uma tarefa como concluída via `POST /tarefas/{id}/concluir`, alterando seu `status` para `"concluída"` e retornando `200 OK`. A operação **deve** ser idempotente: chamá-la em tarefa já concluída retorna `200 OK` sem efeitos colaterais. | Must | RF-03 |
| **RF-004** | O sistema **deve** remover uma tarefa via `DELETE /tarefas/{id}`, retornando `204 No Content` em caso de sucesso. | Must | RF-04 |
| **RF-005** | O sistema **deve** retornar `404 Not Found` quando o `id` informado em RF-003 ou RF-004 não corresponder a nenhuma tarefa existente. | Must | Seção 9 (semântica HTTP) |
| **RF-006** | O sistema **deve** retornar `422 Unprocessable Entity` para violações de schema/validação (ex.: `titulo` ausente/vazio em RF-001, valor de `status` inválido em RF-002), via validação Pydantic. | Must | Seção 9 (semântica HTTP) |
| **RF-007** | O sistema **não deve** expor stack traces em nenhuma resposta de erro (SM-06). | Must | SM-06 |
| **RF-008** | O acesso a dados **deve** ocorrer exclusivamente através da interface abstrata `TarefaRepository`; endpoints **não devem** depender da estrutura de armazenamento concreta. | Must | Art. II |

---

## 5. Critérios de Aceitação

### RF-001 — Criar tarefa
- **CA-01.1:** Dado um corpo com `titulo` válido e `descricao` informada, Quando `POST /tarefas` é chamado, Então o sistema retorna `201 Created` com `id` (UUID v4 string), `status="pendente"`, `data_criacao` em UTC com sufixo `Z`, e os campos `titulo`/`descricao` enviados.
- **CA-01.2:** Dado um corpo com `titulo` válido e sem `descricao`, Quando `POST /tarefas` é chamado, Então a tarefa é criada com `descricao=null` e retorna `201 Created`.

### RF-002 — Listar tarefas
- **CA-02.1:** Dadas tarefas existentes, Quando `GET /tarefas` é chamado sem filtro, Então o sistema retorna `200 OK` com todas as tarefas.
- **CA-02.2:** Dadas tarefas em estados distintos, Quando `GET /tarefas?status=pendente` é chamado, Então o sistema retorna `200 OK` apenas com tarefas de `status="pendente"`.

### RF-003 — Concluir tarefa
- **CA-03.1:** Dada uma tarefa com `status="pendente"`, Quando `POST /tarefas/{id}/concluir` é chamado, Então o `status` passa a `"concluída"` e o sistema retorna `200 OK`.
- **CA-03.2:** Dada uma tarefa já com `status="concluída"`, Quando `POST /tarefas/{id}/concluir` é chamado novamente, Então o sistema retorna `200 OK` sem efeitos colaterais (idempotência).

### RF-004 — Remover tarefa
- **CA-04.1:** Dada uma tarefa existente, Quando `DELETE /tarefas/{id}` é chamado, Então a tarefa é removida e o sistema retorna `204 No Content`.

### RF-005 — Recurso inexistente
- **CA-05.1:** Dado um `id` que não corresponde a nenhuma tarefa, Quando `POST /tarefas/{id}/concluir` ou `DELETE /tarefas/{id}` é chamado, Então o sistema retorna `404 Not Found`.

### RF-006 — Validação
- **CA-06.1:** Dado um corpo sem `titulo` ou com `titulo` vazio, Quando `POST /tarefas` é chamado, Então o sistema retorna `422 Unprocessable Entity`.
- **CA-06.2:** Dado `GET /tarefas?status=<valor_invalido>`, Quando a requisição é processada, Então o sistema retorna `422 Unprocessable Entity`.

### RF-007 — Sem stack traces
- **CA-07.1:** Dada qualquer condição de erro (4xx ou 5xx), Quando a resposta é gerada, Então o corpo não contém stack trace nem detalhes internos de implementação.

### RF-008 — Repositório abstrato
- **CA-08.1:** Dado o código dos endpoints, Quando inspecionado, Então o acesso a dados ocorre via `TarefaRepository` e não há dependência direta da estrutura `dict`/`list`.

---

## 6. Casos de Borda

| ID | Caso de Borda | RF Vinculado | Comportamento Esperado |
|----|---------------|--------------|------------------------|
| **EC-001** | **Estado vazio:** `GET /tarefas` sem nenhuma tarefa cadastrada. | RF-002 | Retorna `200 OK` com lista vazia `[]` (não `404`). |
| **EC-002** | **Filtro sem correspondência:** `GET /tarefas?status=concluída` quando só existem tarefas pendentes. | RF-002 | Retorna `200 OK` com lista vazia `[]`. |
| **EC-003** | **`titulo` vazio ou só espaços:** `POST /tarefas` com `titulo=""`. | RF-001, RF-006 | Retorna `422 Unprocessable Entity`. |
| **EC-004** | **Valor de `status` inválido no filtro:** `?status=arquivada`. | RF-002, RF-006 | Retorna `422 Unprocessable Entity`. |
| **EC-005** | **`id` inexistente em concluir/remover.** | RF-005 | Retorna `404 Not Found`. |
| **EC-006** | **`id` com formato inválido (não UUID):** ex.: `/tarefas/abc/concluir`. | RF-005, RF-006 | Retorna `422` (formato inválido) ou `404`, conforme validação de path; nunca expõe stack trace (RF-007). |
| **EC-007** | **Idempotência de conclusão:** concluir tarefa já concluída. | RF-003 | Retorna `200 OK` sem efeitos colaterais. |
| **EC-008** | **Concorrência / estado em memória:** múltiplas requisições simultâneas com execução em worker único (`--workers 1`, Art. XII, A-01). | RF-008 | Estado consistente garantido pelo worker único; múltiplos workers não são suportados (fora de escopo). |
| **EC-009** | **Efemeridade dos dados:** reinício do processo. | RF-008 | Todos os dados são perdidos por decisão de produto (Efemeridade, Art. XI, A-02); comportamento documentado, não é defeito. |
| **EC-010** | **Limite de dados / `descricao` ausente:** `POST /tarefas` com `descricao` omitida ou `null`. | RF-001 | Tarefa criada com `descricao=null`, `201 Created`. |
| **EC-011** | **Fronteira de permissão:** não há autenticação/autorização nesta versão; nenhum endpoint exige credenciais. | RF-001–004 | Acesso aberto single-tenant (A-03); isolamento por usuário fora de escopo. |
| **EC-012** | **Erro interno inesperado (5xx).** | RF-007 | Resposta de erro genérica sem stack trace nem detalhes internos. |

---

## 7. Fora de Escopo

Os itens a seguir estão explicitamente excluídos desta versão:

1. Autenticação e autorização.
2. Suporte multiusuário / isolamento de dados por usuário.
3. Persistência em banco de dados (RDBMS, NoSQL ou cache externo).
4. Edição de `titulo` ou `descricao` de tarefa já criada.
5. Paginação no endpoint de listagem de tarefas.
6. Escalabilidade horizontal / deploy com múltiplos workers.
7. Endpoint genérico de PATCH (atualização parcial); transições de estado são apenas ações explícitas (Art. V).

---

## 8. Validação de Qualidade

**Validação dos quality gates do checklist:**

- ✅ **Todo RF possui pelo menos um CA** — RF-001→CA-01.x, RF-002→CA-02.x, RF-003→CA-03.x, RF-004→CA-04.1, RF-005→CA-05.1, RF-006→CA-06.x, RF-007→CA-07.1, RF-008→CA-08.1.
- ✅ **Todo papel de usuário aparece em pelo menos um RF** — Consumidor de API referenciado em RF-001 a RF-004.
- ✅ **Nenhum RF contradiz outro** — verificado; transições explícitas (RF-003) consistentes com exclusão de PATCH (Fora de Escopo).
- ✅ **Todos os casos de borda vinculados a um RF específico** — coluna "RF Vinculado" preenchida em EC-001 a EC-012.
- ✅ **Lista de fora de escopo com ≥3 itens** — 7 itens listados.
- ✅ **Sem palavras vagas sem métrica** — objetivos usam metas mensuráveis (100%, mandatório).

**Cobertura de casos de borda (estados vazios, concorrência, fronteiras de permissão, limites de dados):**
- Estados vazios: EC-001, EC-002.
- Concorrência: EC-008 (worker único).
- Fronteiras de permissão: EC-011.
- Limites/validação de dados: EC-003, EC-004, EC-006, EC-010.

**Consistência com o contexto fornecido:** Todos os RFs, status HTTP, conceitos de domínio em português (`tarefa`, `titulo`, `descricao`, `status`, `data_criacao`, `concluir`), restrições arquiteturais (Art. I, II, V, XII), efemeridade (Art. XI) e itens fora de escopo refletem fielmente o documento de contexto. Nenhuma contradição com a Constituição 1.0.0 foi introduzida.

---

A especificação está completa, consistente com o contexto fornecido e aprovada em todos os quality gates do checklist de qualidade.