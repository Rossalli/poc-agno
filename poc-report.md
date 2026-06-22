# POC SDD Workflow com Agno — Relatório técnico

## 1. O que é esta POC

Demonstra como usar o framework [Agno](https://github.com/agno-agi/agno) para construir um **workflow agêntico de SDD** (Software Design Document) com revisão humana. A partir de dois inputs — uma história de produto e uma constituição de projeto —, o pipeline gera um conjunto encadeado de artefatos Markdown, pausando para aprovação humana nos pontos críticos.

O objetivo **não é** produzir o melhor SDD possível, e sim entender, num contexto realista, se e como o Agno resolve:

- Encadeamento de steps com passagem de contexto
- Revisão humana (HITL) com feedback e retry
- Validação e governança de fluxo
- Controle de custos (cache, compressão, métricas)
- Uso de Skills, MCPs, Hooks, Guardrails
- Métricas, auditoria e observabilidade


### Agno Overview

| Dimensão | Situação |
|----------|----------|
| **Licença do framework** | **Apache License 2.0** — permissiva, uso comercial liberado |
| **Custo do framework** | **Gratuito** (open source, self-host) |
| **O que é pago** | Apenas o **Control Plane gerenciado (AgentOS Cloud)** nos planos Pro/Enterprise |
| **Linguagem** | **Python apenas**  |
| **SDK** | Sim — SDK Python; a plataforma de gestão (AgentOS) é opcional |
| **Dados** | Em self-host, tudo (histórico, traces, logs) fica na sua infra |
| **Maturidade** | Estável, primeira release v1.0.0 em 30/jan/2025; última release v2.6.18 em 18/jun/2026 - Repo com 40,8k de estrelas, 5,5k de forks  |

- [Agno — site oficial](https://www.agno.com/)
- [GitHub — agno-agi/agno](https://github.com/agno-agi/agno)

### Pipeline

```
história + constituição
        │
        ▼
  ┌─────────────┐
  │   context   │  Claude Sonnet — sem revisão (lê inputs via GitHub MCP/GithubTools)
  └──────┬──────┘
         │ context.md
         ▼
  ┌──────────────────┐
  │  spec-business   │  Claude Opus — revisão humana (HITL)
  └────────┬─────────┘
           │ spec-b.md
           ▼
  ┌──────────────┐
  │  spec-tech   │  Claude Opus — revisão humana (HITL)
  └──────┬───────┘
         │ spec-t.md
         ▼
  ┌───────────┐
  │   plan    │  Claude Sonnet — revisão humana (HITL)
  └─────┬─────┘
        │ plan.md
        ▼
  ┌───────────┐
  │   tasks   │  Claude Sonnet — sem revisão
  └───────────┘
```

Cada step lê o output dos anteriores via `si.get_step_content("nome")` e escreve seu artefato em `output/`.

---

## 2. O que foi feito

A POC evoluiu em iterações, cada uma testando uma capacidade do Agno:

1. **Pipeline base** — 5 steps sequenciais com agentes Claude especializados, escrevendo artefatos em `output/`.
2. **HITL** — Mecanismo nativo (`requires_output_review` + `on_reject=retry`).
3. **Proteção de PII** — guardrail nativo no input + regex no output.
4. **Persistência** — `SqliteDb` no workflow (resume de runs pausados).
5. **Cache + compressão** — `cache_system_prompt` + `system_prompt_blocks` para o conteúdo estável; `CompressionManager` nos agentes.
6. **GitHub MCP** — leitura dos inputs via servidor MCP nativo (forçou o pipeline a rodar async).
7. **Correções de qualidade**: remoção de chain-of-thought dos artefatos.

Estado atual: run E2E completo, 5/5 artefatos limpos, ~$2,54, com 2 ciclos de reject+retry de HITL. 


**Resumo da execução:**

![t1](prints_run/t1.png)
![t2](prints_run/t2.png)
![t3](prints_run/t3.png)


---

## 3. Funcionalidades do Agno **utilizadas**

| # | Recurso | Como é usado |
|---|---------|--------------|
| 1 | **`Workflow` + `Step`** | 5 steps sequenciais (lista plana); cada `Step` tem `executor`, `max_retries`, `on_error` |
| 2 | **Executor (função custom)** | Cada step é uma função `(StepInput) -> StepOutput`; `context_executor` é `async` (MCP) |
| 3 | **Passagem de contexto** | `si.get_step_content("nome")` lê o output de steps anteriores |
| 4 | **HITL nativo** | `requires_output_review=True, on_reject=OnReject.retry, hitl_max_retries=3` + `arun`/`acontinue_run` |
| 5 | **Persistência** | `db=SqliteDb(db_file=...)` — estado do run persiste; resume por `run_id` |
| 6 | **Skills** | `Skills(loaders=[LocalSkills("skills/")])`; agente chama `get_skill_reference('spec-quality', 'business-checklist.md')` |
| 7 | **MCP nativo** | `MCPTools(...)` passado em `Agent(tools=[...])`; o Agno faz connect/disconnect no `arun` |
| 8 | **GithubTools** | fallback nativo quando o MCP não está configurado |
| 9 | **Pre-hooks / Guardrails** | `PIIDetectionGuardrail(mask_pii=True)` no `context` |
| 10 | **Post-hooks** | `_log_run` e `_check_required_sections` rodam após cada `agent.run()` |
| 11 | **CompressionManager** | comprime tool results acima de `compress_token_limit` (gpt-4o-mini) |
| 12 | **Prompt caching** | `cache_system_prompt=True` + `system_prompt_blocks(cache=True)` para conteúdo estável |
| 13 | **Métricas (RunMetrics)** | `run_output.metrics` → tokens/duração; base do `run-log.md` |
| 14 | **Providers plugáveis** | `Claude` (Anthropic) e `OpenAIChat`; troca isolada em `_claude_model()` |


---

## 4. Funcionalidades do Agno **não utilizadas, mas que existem**

Verificado no pacote instalado (`agno/`):

| Recurso | Módulo | Para quê serviria aqui |
|---------|--------|------------------------|
| **`Condition`** | `agno.workflow` | Executar um step só sob critério (ex.: pular `tasks` se o plano vier vazio) |
| **`Loop`** | `agno.workflow` | Repetir step até `end_condition`/`max_iterations` (ex.: refinar spec) |
| **`Router`** | `agno.workflow` | Rotear dinamicamente por tipo de projeto |
| **`Parallel`** | `agno.workflow` | Gerar specs de módulos independentes em paralelo |
| **`requires_confirmation`** | `agno.workflow` | Pausa **antes** de executar (a POC usa o `requires_output_review`, que pausa depois) |
| **Agent-as-Judge** | `agno.eval.agent_as_judge` | Avaliar qualidade da spec com um modelo (juiz) |
| **Eval: accuracy/performance/reliability** | `agno.eval` | Testes automatizados de qualidade/latência/robustez |
| **Knowledge / RAG** | `agno.knowledge`, `agno.vectordb` | Recuperar contexto de uma base vetorial |
| **Memory** | `agno.memory` (`memory_manager`) | Memória de longo prazo entre sessões |
| **Reasoning** | `reasoning=True`, `reasoning_model` | Raciocínio explícito multi-passo |
| **Structured outputs** | `output_schema=PydanticModel` | Forçar saída em schema validado |
| **Guardrails extras** | `agno.guardrails` | `prompt_injection`, moderação (`openai`) — além do PII |
| **Teams** | `agno.team` | Múltiplos agentes colaborando (em vez de pipeline linear) |
| **AgentOS / Playground** | `agno.os` | Servir o workflow via API/UI web (inclui HITL via web) |
| **Tracing** | `agno.tracing` | Observabilidade/telemetria estruturada |

---

## 5. Feito na mão que o **Agno poderia ter feito** (e como tratamos)

Itens onde havia jeito nativo —  são escolha consciente:

| Feito na mão (antes) | Nativo do Agno | Situação |
|----------------------|----------------|----------|
| Validação de qualidade por regex (`_check_required_sections`) | `agno.eval.agent_as_judge` ou guardrail custom | ⚠️ mantido manual (check determinístico e barato; juiz é evolução |
| Laço `while is_paused` no `__main__` | (Agno provê o mecanismo de pausa/resume, mas o loop de orquestração dev escreve) | ✔️ inerente |

---

## 6. Feito na mão que o **Agno não provê**

Itens sem equivalente nativo — precisaram de código próprio:

| Feito na mão | Por quê (o Agno não cobre) |
|--------------|----------------------------|
| **Custo em USD para Claude** (`_estimate_cost`, `_ANTHROPIC_PRICING`) | O Agno **não calcula custo para Claude**; só expõe tokens. Mantemos tabela de preços. |
| **Tabela de métricas consolidada** (`_run_metrics` + `_print_metrics`) | O Agno só agrega métricas de steps tipo agent/team, **não de executors-função** customizados. |
| **Gate de custo/budget** | Não existe gate nativo que aborta por teto de custo/token; seria manual lendo `session_metrics`. |
| **Strip de chain-of-thought** (`_strip_preamble`) | O Agno não limpa o preâmbulo "I'll fetch…" que o modelo emite antes do artefato. |
| **2ª camada de PII no output** (`_mask_pii` por regex) | O `PIIDetectionGuardrail` atua no **input**; a varredura do **output gerado** é nossa. |
| **UX de revisão no terminal** (`_prompt_reviewer`) | O Agno provê o *mecanismo* (pausa + requirements), não a **interface** CLI (a/r/q + feedback). |
| **Validador agnóstico de idioma** | A heurística EN+PT de seções obrigatórias é específica do nosso caso. |

---

## 7. Artefatos que compõem a execução do workflow

Os "blocos de montar" do Agno usados (e o papel de cada um):

| Artefato | O que é |
|----------|---------|
| **`Workflow`** | Orquestra a execução: recebe `steps=[...]`, opcional `db=`. Métodos: `run`/`arun` (executa) e `continue_run`/`acontinue_run` (retoma de uma pausa). |
| **`Step`** | Uma etapa do pipeline. Aponta para um `executor` (ou `agent`/`team`) e carrega config: `name`, `max_retries`, `on_error`, `requires_output_review`, `on_reject`, `hitl_max_retries`. |
| **`executor`** | A função que faz o trabalho do step: assinatura `(StepInput) -> StepOutput`. Pode ser `def` ou `async def` (async é exigido pelo MCP). |
| **`StepInput` (`si`)** | Entrada do executor. Dá acesso ao input do workflow (`si.input`), aos outputs anteriores (`si.get_step_content("nome")`) e a dados injetados (`si.additional_data["rejection_feedback"]`). |
| **`StepOutput`** | Retorno do executor (`StepOutput(content=...)`). Vira o conteúdo lido pelos próximos steps. |
| **`Agent`** | O agente LLM dentro do executor: `model`, `tools`, `skills`, `instructions`, `pre_hooks`, `post_hooks`, `compression_manager`. Métodos `run`/`arun`. |
| **`StepRequirement`** | Objeto de uma pausa HITL. Exposto em `result.active_step_requirements`; tem `needs_output_review`, `confirm()`, `reject(feedback=...)`, `step_name`. |
| **`RunOutput` / `WorkflowRunOutput`** | Resultado de um run: `.content`, `.status` (`RunStatus.paused/completed/error`), `.is_paused`, `.metrics`. |
| **Hooks** | `pre_hooks` (antes do modelo, ex.: guardrail) e `post_hooks` (após, ex.: log/validação). O Agno injeta só os parâmetros que a função declara. |

Fluxo de um step com HITL:

```
arun() → executor roda → StepOutput → (requires_output_review) → PAUSA
   → result.is_paused == True, result.active_step_requirements
   → confirm()  → acontinue_run() → próximo step
   → reject(fb) → acontinue_run() → re-executa o step com fb em additional_data
```

---

## 8. Configurações que o Agno permite (limites, gates, judges, etc.)

### Limites
- **`max_tokens`** (por chamada do modelo) — teto de tokens gerados.
- **`hitl_max_retries`** — máximo de regenerações por step em HITL.
- **`max_iterations`** (em `Loop`) — teto de repetições.
- **`max_retries`** + **`on_error`** (em `Step`) — re-tentativas técnicas e política de erro (`fail`/`skip`).
- **`timeout`** (no modelo) e **`hitl_timeout`** + **`on_timeout`** (`cancel`/`skip`/`approve`).
- **`compress_token_limit`** — gatilho da compressão de tool results.

### Gates / controle de fluxo
- **`requires_output_review`** — pausa após executar (revisar artefato). ← usado na POC.
- **`requires_confirmation`** — pausa antes de executar.
- **`on_reject`** — `retry` / `skip` / `cancel` / `else_branch`.
- **`Condition`** (executa sob critério), **`Loop`** (`end_condition`), **`Router`** (escolhe ramo).
- ⚠️ **Gate de custo/budget NÃO é nativo** — precisa de checagem manual de `session_metrics`.

### Judges / avaliação
- **`agno.eval.agent_as_judge`** — agente avaliador (LLM-as-judge).
- **`agno.eval`** — `accuracy`, `performance`, `reliability`.

### Guardrails
- **`PIIDetectionGuardrail`** (usado), **`prompt_injection`**, **moderação** (`openai`), e base para custom — todos como `pre_hooks`.

### Qualidade / capacidade do agente
- **`output_schema`** — saída estruturada (Pydantic).
- **`reasoning` / `reasoning_model` / `reasoning_min_steps` / `reasoning_max_steps`**.
- **`knowledge` (RAG) / `knowledge_filters` / `knowledge_retriever`**.
- **`memory_manager` / `num_history_runs`** — memória e histórico.

### Custo / performance
- **`cache_system_prompt`**, **`system_prompt_blocks(cache=True)`**, **`cache_tools`**, **`extended_cache_time`** — prompt caching (Anthropic).
- **`compression_manager`** — compressão de tool results.
- **Providers plugáveis** — ~30 (OpenAI, Google, Bedrock, Groq, Mistral, Ollama…), trocando só o `model=`.

### Persistência / operação
- **`db=`** (`SqliteDb`, Postgres, Redis…) — estado, sessões, resume.
- **`AgentOS`** — servir via API/UI (HITL web); **`tracing`** — telemetria.
