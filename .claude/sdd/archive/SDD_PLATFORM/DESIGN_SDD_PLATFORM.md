# DESIGN — Plataforma de Workflows SDD

> Fase 2 (Design) do workflow AgentSpec · derivado de `DEFINE_SDD_PLATFORM.md`
> Data: 2026-06-23 · **Versão: v2** · Status: ✅ **Shipped** (arquivado 2026-06-23)
>
> **Changelog v2 (pós self-review):** ADR-9 (resolução de alias *late-bound* por local de execução, H1)
> e ADR-10 (política não-interativa via `interaction`, H2); nova §4.1 (modelo de iterações e custo, M1);
> regra de segredos no engine (M2, ADR-4); ressalva de resume (M3); auth/identidade de time (M4, §11);
> notas L1–L4; **ADR-11** (MVP sem versionamento de workflow — corte YAGNI, evolução futura). Achados em `DESIGN` self-review.

---

## 1. Visão geral da arquitetura

Quatro componentes, uma biblioteca de runtime **compartilhada** (`sdd_core`) consumida tanto pelo
harness local quanto pelo engine — para que execução local e remota usem **o mesmo código** e não
divirjam.

```
                         ┌──────────────────────────────────────────┐
   TIME DE PLATAFORMA →  │  REGISTRY (serviço FastAPI)               │
   (publica base)        │  • base workflows (publicadas)           │
                         │  • overlays de time (TL: enable+custom)  │
   TECH LEAD ──────────► │  • merge base+overlay + validação limites│
   (seleciona/customiza) │  • aliases → provider/modelo + capability │
                         └───────────────┬──────────────────────────┘
                                         │  GET workflow resolvido (base+overlay, aliases resolvidos)
                                         ▼
   DEV (terminal)   ┌───────────────────────────────────────────────┐
   sdd run ───────► │  CLI  (sdd_cli)                               │
                    │  • lista catálogo do time                    │
                    │  • valida JSON vs schema                      │
                    │  • monta Agno Workflow via sdd_core.builder  │
                    │  • loop HITL (revisor a/r/q) + relatório custo│
                    └───────┬───────────────────────────────────────┘
                            │  Agno Workflow.arun()  (orquestrador no lado do dev)
                            ▼
              ┌─────────── por step: dispatch conforme step.execution ───────────┐
              │                                                                   │
        execution:"local"                                            execution:"engine"
              │                                                                   │
              ▼                                                                   ▼
   ┌──────────────────────┐                                   ┌──────────────────────────┐
   │ HARNESS LOCAL        │   sdd_core.run_step()             │ ENGINE API (FastAPI)     │
   │ (in-process)         │◄──── MESMA função ────►           │ POST /steps/execute      │
   │ chaves/MCP/skills    │                                   │ chaves corporativas      │
   │ do DEV               │                                   │ chama sdd_core.run_step()│
   └──────────┬───────────┘                                   └────────────┬─────────────┘
              │ artefato + métricas                                        │ artefato + métricas
              └───────────────────────────► run workspace ◄────────────────┘
                                            (output/<run_id>/*.md)
```

**Princípio central (ADR-1 + ADR-7):** o **Agno é o orquestrador** e roda no **lado do dev** (CLI).
O *split de execução* vive **dentro do executor do step**: um step `local` chama
`sdd_core.run_step()` em processo; um step `engine` faz HTTP para o engine, que chama **a mesma**
`sdd_core.run_step()` server-side. HITL, encadeamento e custo são geridos pelo orquestrador,
independentes de onde o step rodou.

## 2. Componentes

| Componente | Pacote | Papel |
|-----------|--------|-------|
| **Core/runtime** | `sdd_core` | Schema+models, builder JSON→Agno, `run_step`, resolver de alias, cost, checks, HITL, report. Lib compartilhada. |
| **CLI** | `sdd_cli` | Cliente do dev: `list`, `validate`, `run`. Orquestra o Agno Workflow e o loop HITL. |
| **Registry** | `sdd_registry` | Serviço: publish (plataforma), enable+overlay (TL), merge base+overlay, resolução de aliases, catálogo por time. |
| **Engine** | `sdd_engine` | Serviço simplificado: executa um step `engine` via `sdd_core.run_step` com chaves corporativas. |

## 3. Fluxo de dados (run ponta-a-ponta)

1. Dev: `sdd run sdd-padrao --story-id ABC --repo-name org/repo`.
2. CLI → Registry: `GET /teams/{team}/workflows/sdd-padrao/resolved` → JSON **resolvido** (base+overlay mesclados, aliases já mapeados para provider/modelo concretos).
3. CLI valida o JSON contra `workflow.schema.json` e monta o `Workflow` Agno via `sdd_core.builder.build(workflow)`.
4. `Workflow.arun()` executa os steps. Para cada step, o executor genérico despacha por `step.execution`:
   - `local` → `run_step(step, inputs, env=dev)` em processo (chaves/MCP/skills do dev).
   - `engine` → `EngineClient.execute(step, inputs)` → engine roda `run_step(..., env=corp)` e devolve o artefato + métricas.
5. Pós-step (em ambos os casos, no orquestrador): rodar `checks`, contabilizar custo, aplicar gates de budget (`on_exceed`), `strip_preamble`, gravar artefato no **run workspace** (`output/<run_id>/`).
6. Steps com `gate` HITL: o `Workflow` pausa (`requires_output_review`); o CLI roda o loop de revisão (a/r/q) e resume (`acontinue_run`), reinjetando feedback no reject.
7. Fim: relatório de custo local (tokens/USD/duração por step e total). Estado persistido em `SqliteDb` para resume.

## 4. Decisões de arquitetura (ADRs inline)

### ADR-1 — Agno orquestra no lado do dev; split vive no executor
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Contexto:** execução é híbrida (local ↔ engine); precisamos decidir onde mora a orquestração.
**Escolha:** o `Workflow` Agno roda no CLI (dev). Cada step é um executor genérico que despacha local/engine.
**Racional:** steps `local` precisam de MCP/contexto/chaves do dev — só rodam bem in-process. Manter o Agno como orquestrador evita reimplementar pausa/resume/encadeamento.
**Rejeitadas:** (a) orquestrar no engine (server-side) — quebra MCP/contexto local, mais infra; (b) orquestrador próprio fora do Agno — reinventa o motor.
**Consequências:** o engine fica **stateless por step** (executa 1 step e volta); o dev precisa de conectividade ao engine para steps `engine`.

### ADR-2 — Schema: JSON Schema (contrato) + Pydantic v2 (runtime)
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** `workflow.schema.json` (JSON Schema 2020-12) é o contrato de autoria/validação; modelos Pydantic v2 são a forma carregada em runtime.
**Racional:** JSON Schema dá validação agnóstica de linguagem (TL/plataforma editam JSON); Pydantic dá tipos e parsing no runtime (e já é a base do Agno).
**Rejeitadas:** só Pydantic (sem contrato externo versionável); só jsonschema (sem modelo tipado no runtime).
**Consequências:** manter os dois em sincronia — Pydantic gera/valida contra o JSON Schema em teste (CI).

### ADR-3 — Registry resolve merge e aliases server-side
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** o registry entrega ao CLI um workflow **já resolvido** (base+overlay mesclados, aliases mapeados, limites validados).
**Racional:** governança não pode depender do cliente; centralizar evita bypass e lógica duplicada.
**Rejeitadas:** merge/resolução no cliente — risco de burlar limites; duplicação de regra.
**Consequências:** o CLI confia no registry; o engine **revalida** limites como defesa em profundidade.
**Emenda v2 (ADR-9):** o registry resolve o **merge e os limites**, mas a **resolução final alias→modelo é late-bound** por local de execução (ver ADR-9) — o registry entrega o **alias + restrições de capability**, não o modelo concreto cravado.

### ADR-4 — Artefatos de step `engine` trafegam no payload da API (engine stateless)
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** no MVP, o CLI envia os artefatos de input no corpo do `POST /steps/execute` e recebe o output na resposta. Sem object store compartilhado.
**Racional:** o engine do MVP existe só para **validar a dependência de execução** (SC-2); artefatos de SDD são Markdown pequeno.
**Rejeitadas:** blob store compartilhado (S3/GCS) — infra que o MVP simplificado não precisa.
**Consequências:** limite prático de tamanho de artefato via HTTP; migrar para object store é trabalho de v2 quando o engine crescer.
**Regra de segredos (M2):** steps `engine` **não recebem** `sensitive_inputs` do dev no payload — o engine opera com **chaves corporativas** próprias (domínio de chave separado). Se um step precisa de segredo do dev, ele deve ser `execution:"local"`. A validação do schema/registry **rejeita** um step `engine` que declare dependência de `sensitive_inputs`.
**Ressalva de resume (M3):** o `SqliteDb` (resume) é **dev-side**. Como o engine é stateless por step, um step `engine` interrompido no meio **não** é retomável — ele é **re-executado** do início no resume (idempotência por artefato de output). Workflows só-`local` têm resume completo; com steps `engine`, o resume re-roda o step engine pendente.

### ADR-5 — `gate` estruturado restaura o loop HITL da POC
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** substituir `gate:"hma"` (binário) por objeto: `gate: { type: "review"|"none", on_reject: "retry"|"skip"|"cancel", max_retries: int }`. Mapeia para Agno `requires_output_review` + `on_reject` + `hitl_max_retries`, com feedback reinjetado no prompt.
**Racional:** o loop reject→retry+feedback é o recurso central da POC (FR-5); o schema do rascunho o havia perdido.
**Rejeitadas:** manter `hma` binário (perde feedback/retries).
**Consequências:** o JSON schema ganha um objeto `gate`; aliases de compatibilidade (`"hma"`→`{type:review,on_reject:retry,max_retries:3}`) podem ser aceitos na validação para não quebrar o rascunho.

### ADR-6 — Custo calculado pela plataforma; budget como check de runtime
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** portar a tabela de preços + `_estimate_cost` da POC para `sdd_core.cost`; gates `per_call`/`per_step`/`per_run` avaliados no orquestrador com `on_exceed` (`warning`|`pause-confirm`|`stop`), default **`warning`** no MVP.
**Racional:** Agno não precifica Claude; visão de custo (O5) exige cálculo próprio.
**Rejeitadas:** depender das métricas do Agno (só tokens).
**Consequências:** manter a tabela de preços versionada e datada; cobertura cross-provider depende de termos preço por provider.

### ADR-7 — `run_step` como unidade de execução compartilhada
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** uma única função `sdd_core.run_step(step, inputs, env, secrets) -> StepResult` constrói o `Agent` Agno (resolver→modelo, skills, mcps, hooks) e o executa. CLI a chama para steps `local`; o engine a chama no handler HTTP para steps `engine`.
**Racional:** garante que execução local e remota sejam **bit-a-bit a mesma lógica** — sem drift.
**Rejeitadas:** runtime duplicado no engine.
**Consequências:** `sdd_core` não pode depender de detalhes só-CLI (stdin) nem só-engine (HTTP) — fronteiras limpas.

### ADR-8 — `checks` como registry declarativo de post-hooks
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 |

**Escolha:** `checks` mapeiam para um catálogo `name → callable` (`sensitive_content`→PII; `language`→checagem EN/PT), aplicados como post-hooks com `on_fail` (`pause`|`retry`).
**Racional:** porta os post-hooks da POC para forma declarativa governável.
**Rejeitadas:** checks hardcoded por step no código.
**Consequências:** catálogo de checks é built-in no MVP (custom checks → v2).

### ADR-9 — Resolução de alias é *late-bound* por local de execução (H1)
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 (self-review v2) |

**Contexto:** o ADR-3 resolvia alias→modelo concreto no registry. Mas um step `local` roda com as
**chaves do dev**; se o registry cravar um provider que o dev não tem chave localmente, o step falha em runtime.
**Escolha:** o registry entrega **alias + restrições** (`requirements.capabilities`, `min_context_tokens`, e os limites já validados). A **resolução final alias→(provider,modelo)** acontece **no local de execução**:
- step `local` → resolve contra os **providers/chaves disponíveis no harness do dev** (perfil local);
- step `engine` → resolve contra os **providers/chaves corporativos** do engine.
A resolução valida capability/context-window e **falha claramente** se nenhum provider disponível ali satisfaz o alias.
**Racional:** alias e disponibilidade de chave são acoplados; resolver sem conhecer o local de execução produz falha tardia. Late-binding mantém a governança (restrições vêm do registry) sem amarrar provider ao ambiente errado.
**Rejeitadas:** resolução 100% server-side no registry (ADR-3 original) — ignora chaves do local de execução.
**Consequências:** `sdd_core.resolver` recebe um **perfil de providers do ambiente** (local vs engine) além do alias + restrições. O mesmo alias pode resolver para providers diferentes em ambientes diferentes (desejável). O registry mantém o **mapa de aliases/capabilities** como fonte da verdade das restrições.

### ADR-10 — Política não-interativa explícita via `interaction` (H2)
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 (self-review v2) |

**Contexto:** gate HITL, `check on_fail:"pause"` e `limits.on_exceed:"pause-confirm"` assumem um revisor no TTY. Em run headless/CI — ou no próprio step `engine`, sem humano do lado — esses pontos de pausa **travam (deadlock)**.
**Escolha:** formalizar o campo `interaction` (já presente no rascunho como `"ask"`) com enum **`ask` | `auto` | `fail`**, em nível de run (flag do CLI) e opcionalmente por step. Toda pausa (gate, check `pause`, budget `pause-confirm`) consulta a política efetiva:
- `ask` → comportamento interativo (TTY) como a POC;
- `auto` → resolve sem humano pela regra default do ponto (gate→aprova; check `pause`→trata como `fail`; budget `pause-confirm`→aplica `stop`);
- `fail` → aborta o run com erro claro em qualquer ponto que exigiria humano.
**Racional:** a plataforma precisa rodar em CI/automação; pausas sem TTY não podem deadlock. Step `engine` é sempre não-interativo por natureza.
**Rejeitadas:** assumir TTY sempre (POC) — inviabiliza CI e o engine.
**Consequências:** o CLI default é `ask`; `--non-interactive` força `auto`/`fail`. Steps `engine` herdam `auto`/`fail` (nunca `ask`) — logo um step `engine` com `gate:"review"` deve resolver via política, não esperar humano no engine.

### ADR-11 — MVP sem versionamento de workflow (corte YAGNI)
| | |
|--|--|
| **Status** | Accepted · 2026-06-23 (self-review v2) |

**Contexto:** o L4 levantou a compatibilidade base↔overlay por versão. Versionamento completo (múltiplas versões coexistindo, pin de overlay, migração) é caro e não é necessário para provar os SC do MVP.
**Escolha:** no MVP, **cada workflow tem exatamente uma versão "corrente"**. O campo `version` permanece no schema (informativo), mas **não há lógica de compatibilidade**: publicar uma base atualiza a corrente; o overlay do TL sempre se aplica sobre a corrente. Sem `base_version` pin, sem coexistência de versões.
**Racional:** elimina a complexidade de M4-adjacente (compat/migração) sem afetar SC-1/2/3. Mantém o campo `version` para não quebrar o schema quando o versionamento entrar.
**Rejeitadas:** versionamento semântico completo no MVP — esforço desproporcional ao valor agora.
**Consequências (evolução futura — manter em vista):** ao publicar uma base atualizada, overlays existentes passam a aplicar sobre ela **sem validação de compat** — risco aceito no MVP (poucos workflows, time pequeno). **v2** traz: pin de `base_version` no overlay, coexistência de versões, e sinalização ao TL para re-aplicar overlay quando a base muda de forma incompatível.

## 4.1 Modelo de iterações e custo (M1)

Quatro fontes distintas de repetição, **todas contam no budget**:

| Contador | Origem | Escopo | Teto |
|----------|--------|--------|------|
| tool-loop do agente | Agno (chamadas de tool dentro de 1 run) | dentro de um step | `per_step.max_iterations` |
| retry de gate (HITL reject) | `gate.max_retries` | re-executa o step | `gate.max_retries` |
| retry de check (`on_fail:"retry"`) | `checks[]` | re-executa o step | **novo:** `check.max_retries` (default 1) |
| retry técnico | `Step(max_retries=...)` Agno (erro) | re-executa o step | default 0 (como a POC) |

**Regras:** (1) `per_step.max_iterations` governa **só** o tool-loop interno; não confundir com re-execuções de step. (2) **Toda** re-execução (gate/check/técnico) gera novas chamadas ao modelo e **acumula custo** — `cost.account` soma cada tentativa. (3) O teto combinado de re-execuções de um step é `gate.max_retries + check.max_retries` para não estourar custo silenciosamente.

## 5. Manifesto de arquivos

> Estrutura-alvo (monorepo Python). O `/build` decide se reusa o repo `poc-agno` ou inicia novo;
> recomendo **novo layout `src/`** preservando `sdd-workflow.py` como referência até a paridade (SC-1).

| # | Arquivo | Ação | Propósito | Deps |
|---|---------|------|-----------|------|
| 1 | `schemas/workflow.schema.json` | Create | Contrato JSON Schema 2020-12: inclui `gate` como **objeto** `{type,on_reject,max_retries}` (compat string `"hma"`, ADR-5), `interaction` enum `ask\|auto\|fail` (ADR-10), `check.max_retries` (§4.1). Step `engine` **não** pode declarar `sensitive_inputs` (ADR-4) | — |
| 2 | `packages/sdd_core/models.py` | Create | Modelos Pydantic v2 (Workflow, Step, Gate, Limits, Model, Uses, Check) | 1 |
| 3 | `packages/sdd_core/loader.py` | Create | Carrega + valida JSON (jsonschema + Pydantic); aceita compat `gate:"hma"` | 1,2 |
| 4 | `packages/sdd_core/resolver.py` | Create | Alias + restrições + **perfil de providers do ambiente (local/engine)** → (provider,model,params); valida `capabilities`/`min_context_tokens` (ADR-9); instancia modelo Agno | 2 |
| 4b | `packages/sdd_core/env_profile.py` | Create | Descobre providers/chaves disponíveis no ambiente (dev local vs engine corp) — entrada do resolver (ADR-9) | — |
| 4c | `packages/sdd_core/interaction.py` | Create | Política `ask`/`auto`/`fail` (ADR-10); resolve cada ponto de pausa (gate/check/budget) conforme contexto | 2 |
| 5 | `packages/sdd_core/checks.py` | Create | Catálogo de checks (`sensitive_content`, `language`) + regex PII (porta da POC) | 2 |
| 6 | `packages/sdd_core/cost.py` | Create | Tabela de preços + `estimate_cost` + gates de budget `on_exceed` (porta da POC) | 2 |
| 7 | `packages/sdd_core/run_step.py` | Create | **Unidade de execução compartilhada**: monta `Agent`, roda, aplica checks, strip preamble, métricas | 2,4,5,6 |
| 8 | `packages/sdd_core/builder.py` | Create | JSON→Agno `Workflow`: step→executor genérico com dispatch local/engine + gate HITL | 2,3,7,9 |
| 9 | `packages/sdd_core/dispatch.py` | Create | `LocalRunner` (in-process) e `EngineClient` (HTTP) — escolha por `step.execution` | 7 |
| 10 | `packages/sdd_core/hitl.py` | Create | Loop revisor (a/r/q) + pausa/resume (porta de `_prompt_reviewer`) | 2 |
| 11 | `packages/sdd_core/report.py` | Create | Relatório de custo/métricas por step e total (porta de `_run_metrics`) | 6 |
| 12 | `packages/sdd_core/secrets.py` | Create | `sensitive_inputs`: injeta em tools/MCP; nunca loga/grava | 2 |
| 13 | `packages/sdd_cli/main.py` | Create | CLI `list`/`validate`/`run`; orquestra Workflow + HITL + report | 3,8,10,11,14 |
| 14 | `packages/sdd_cli/registry_client.py` | Create | Cliente HTTP do registry (catálogo, workflow resolvido); envia **identidade/time** do dev (M4) | 25 |
| 25 | `packages/sdd_core/identity.py` | Create | Identidade do dev + time (token/perfil); usada por CLI→registry e CLI→engine (M4) | — |
| 15 | `packages/sdd_registry/app.py` | Create | FastAPI: publish, enable, overlay, catálogo, `/resolved` | 16,17,18 |
| 16 | `packages/sdd_registry/store.py` | Create | Storage (SQLite no MVP): base workflows, overlays, aliases | — |
| 17 | `packages/sdd_registry/merge.py` | Create | Merge base+overlay + validação de limites do overlay | 2,16 |
| 18 | `packages/sdd_registry/aliases.py` | Create | Tabela alias→provider/modelo + matriz de capabilities | 16 |
| 19 | `packages/sdd_engine/app.py` | Create | FastAPI: `POST /steps/execute` → `run_step` com chaves corp; revalida limites | 7,6 |
| 20 | `packages/sdd_engine/auth.py` | Create | AuthN do engine + carga de chaves corporativas | — |
| 21 | `examples/sdd-padrao.json` | Create | Workflow de paridade-POC (SC-1) | 1 |
| 22 | `examples/sdd-split-demo.json` | Create | Workflow com ≥1 step `local` e ≥1 `engine` (SC-2) | 1 |
| 23 | `pyproject.toml` (workspace) | Create | Workspace + deps (agno, anthropic, openai, pydantic, jsonschema, fastapi, httpx, typer) | — |
| 24 | `tests/...` | Create | Ver §7 | vários |

## 6. Padrões de código (copy-paste ready)

**Executor genérico com dispatch (núcleo do `builder.py`):**
```python
def make_executor(step: StepModel, ctx: RunContext):
    async def executor(si: StepInput) -> StepOutput:
        inputs = collect_inputs(si, step)                 # encadeamento por artefato nomeado
        feedback = (si.additional_data or {}).get("rejection_feedback", "")
        if step.execution == "local":
            result = await ctx.local.run(step, inputs, feedback, ctx.env, ctx.secrets)
        else:  # "engine"
            result = await ctx.engine.execute(step, inputs, feedback)  # HTTP → run_step server-side
        content = strip_preamble(result.content)
        run_checks(step.checks, content, ctx)             # on_fail: pause/retry
        ctx.cost.account(step, result.metrics)            # budget gates (on_exceed)
        write_artifact(ctx.run_id, step.outputs, content)
        return StepOutput(content=content)
    return executor
```

**`gate` → kwargs HITL do Agno (no `builder.build`):**
```python
def gate_kwargs(gate: GateModel) -> dict:
    if gate.type == "none":
        return {}
    return dict(requires_output_review=True,
                on_reject=OnReject(gate.on_reject),
                hitl_max_retries=gate.max_retries)
```

**Resolução de alias com checagem de capability (`resolver.py`):**
```python
def resolve(alias: str, required_caps: list[str], table: AliasTable) -> ResolvedModel:
    candidate = table.lookup(alias)                       # ex.: "opus" → (anthropic, claude-opus-4-8)
    missing = set(required_caps) - candidate.capabilities
    if missing:
        raise CapabilityError(alias, missing)             # falha clara (AT-6)
    return candidate  # builder instancia Claude(...) ou OpenAIChat(...) conforme provider
```

**Merge base+overlay com validação de limite (`registry/merge.py`):**
```python
def merge(base: dict, overlay: dict) -> dict:
    merged = deep_copy(base)
    apply_step_overrides(merged, overlay.get("step_overrides", {}))  # model/gate/limits por step id
    append_extra(merged, overlay.get("extra_steps", []), overlay.get("extra_inputs", {}))
    assert_within_limits(merged, base)                    # overlay não pode exceder caps da base (AT-8)
    return merged
```

## 7. Estratégia de testes

| Tipo | Escopo | Ferramentas | Mapeia |
|------|--------|-------------|--------|
| Unit | `loader` (valida/recusa JSON, compat `hma`), `cost` (estimate + gates), `resolver` (capability ok/fail), `checks` (PII/lang), `merge` (override + rejeição de limite) | pytest | FR-1/5/7/8/9/10/12 |
| Integração | Registry API (publish/enable/overlay/`resolved`), Engine API (`/steps/execute`), CLI `run` contra engine stub | pytest + httpx | FR-3/4/6/12 |
| Contrato | Pydantic ↔ JSON Schema em sincronia | pytest + jsonschema | ADR-2 |
| E2E | **SC-1** paridade-POC (run só-JSON gera artefatos equivalentes a `output_demo/`); **SC-2** split (workflow `sdd-split-demo` local+engine ponta-a-ponta); **SC-3** governança (publish→enable→dev roda só catálogo, custo reportado) | pytest + serviços locais | SC-1/2/3, AT-1..AT-8 |

**Prioridade de implementação (fatia vertical, ADR Abordagem A):** primeiro `sdd_core` + CLI rodando
`examples/sdd-padrao.json` 100% local (prova SC-1), depois registry (SC-3), depois engine + `sdd-split-demo` (SC-2).

## 8. Perguntas em aberto do DEFINE — resolução

| DEFINE §9 | Resolução no design |
|-----------|---------------------|
| Q1 modelo de dados registry / merge base↔overlay | **ADR-3 + merge.py**: base e overlay são registros separados no store; merge server-side com `assert_within_limits`; engine revalida. |
| Q2 (resolvida) customização TL | Modelada como `overlay` (step_overrides + extra_steps/inputs) — FR-12. |
| Q3 resolução de aliases | **ADR-9 (revisa ADR-3)**: registry guarda mapa/restrições; resolução final **late-bound** no local de execução (local=chaves do dev, engine=corp), capability/context-window-checked. |
| Q4 enum `execution` / dispatch / artefatos | **ADR-1/4 + dispatch.py**: `local|engine`; artefatos no payload (MVP). |
| Q5 cache/compressão | Default do runtime no `run_step` (porta da POC: `cache_system_prompt` + compression); **não** vai ao schema no MVP. |
| Q6 enum de `gate` | **ADR-5**: `{type,on_reject,max_retries}`; aceita compat `"hma"`. |
| Q7 `prompt` por step | `prompt` **opcional**; se ausente, o step deriva instrução das `uses.skills`. Schema marca um dos dois obrigatório. |
| Q8 workflow de teste do split | `examples/sdd-split-demo.json` (item 22). |

## 8.1 Riscos conhecidos e mitigações (self-review v2)

| # | Risco | Severidade | Mitigação no design |
|---|-------|-----------|---------------------|
| H1 | Alias resolvido pode não ter chave no local de execução | Alto | **ADR-9** (resolução late-bound por ambiente) |
| H2 | Pausas (gate/check/budget) travam sem TTY | Alto | **ADR-10** (`interaction: ask/auto/fail`) |
| M1 | "Iterações/retries" conflados; custo subcontado | Médio | **§4.1** (4 contadores; todo retry conta no budget) |
| M2 | Segredo do dev cruzando para o engine | Médio | **ADR-4** (engine não recebe `sensitive_inputs`; segredo ⇒ step `local`) |
| M3 | Resume incompleto p/ steps `engine` | Médio | **ADR-4** (re-executa step engine no resume; idempotência por output) |
| M4 | Auth + identidade de time não desenhada | Médio | `identity.py` (item 25); registry conhece o time do dev via token (cobre AT-3) |
| L1 | `per_call` limits são reativos (pós-step) | Baixo | Documentar: `per_call` é **observacional/aviso** no MVP; prevenção (pré-flight de tokens) → v2 |
| L2 | `resolver` em core vs ADR-3 (registry resolve) | Baixo | Resolvido por ADR-9: registry dá restrições; `core.resolver` resolve no ambiente. Registry importa `core` p/ validar |
| L3 | Encadeamento por arquivo assume fluxo linear | Baixo | **Restrição declarada:** MVP é pipeline **linear** (ordem da lista); steps extras do overlay entram por posição declarada; DAG → v2 |
| L4 | Compat de versão base↔overlay | Baixo | **Fora do MVP (ADR-11):** workflow tem versão única corrente; sem pin/compat. Versionamento (pin `base_version`, coexistência, sinalização) → **v2** |

## 9. Quality Gate

- [x] Diagrama de arquitetura claro (§1)
- [x] Decisões com racional (ADR-1..8)
- [x] Manifesto de arquivos completo (§5, 24 itens)
- [x] Padrões copy-paste (§6)
- [x] Estratégia de testes cobre requisitos e SC (§7)
- [x] Sem dependências circulares (core ← cli/engine; registry isolado; deps unidirecionais)

## 10. Próximo passo

```
/build .claude/sdd/features/DESIGN_SDD_PLATFORM.md
```
