# BRAINSTORM — Plataforma de Workflows SDD

> Fase 0 (Brainstorm) do workflow AgentSpec · gerado a partir de diálogo
> Data: 2026-06-23 · Status: pronto para `/define`

---

## 1. Ideia original (do usuário)

> Sair de uma POC e ir para algo melhor estruturado. Permitir que **desenvolvedores**
> executem workflows pré-determinados de SDD **sem sair da IDE (terminal)**. Permitir
> que **líderes técnicos** configurem e governem os workflows disponíveis para o time.
> Ser **agnóstico de provider**. Fornecer **visão de custos**. Ter um **JSON que seja o
> schema do workflow** e usar o **Agno como motor**.

## 2. Contexto do projeto

Hoje existe `poc-agno` — uma POC (`sdd-workflow.py`, arquivo único) onde o pipeline de
SDD (context → spec-business → spec-tech → plan → tasks) está **hardcoded em Python**.
Cada step é uma função `executor` que monta um `Agent` Agno, com config embutida no
código: modelo, gate HITL, hooks, skills, MCP, guardrails, caching, custo estimado à mão.

**A virada central desta plataforma:** o workflow deixa de ser *código* e passa a ser
**dado** — um JSON interpretado por um runtime genérico sobre o Agno. Esse é o risco #1
e o que o MVP precisa provar primeiro.

## 3. Perguntas de descoberta (e respostas)

| # | Pergunta | Resposta |
|---|----------|----------|
| 1 | Forma de entrega para o dev "sem sair do terminal" | **CLI + registry central** |
| 2 | O que o tech lead governa | Workflow canônico com steps + sugestões (modelo, gate, limites, MCP, skills); TL **customiza** e **adiciona steps/inputs extras** |
| 3 | Profundidade de visão de custos | Mistura de relatório local + agregação + budget, **com ação configurável no estouro** (continuar+reportar / abortar / etc.) — não necessariamente aborta |
| 4 | Agnosticidade de provider | **Aliases governados** + **fallback automático** (fallback depois adiado p/ v2) |
| 5 | Grounding / samples | POC atual + **rascunho de JSON** (não encontrado neste repo — incorporar no `/define`) |

## 4. Arquitetura conceitual (4 peças nomeadas pelo usuário)

| Peça | Papel | Onde executa |
|------|-------|--------------|
| **CLI** | cliente no terminal do dev; dispara runs, mostra custo | máquina do dev |
| **Registry (portal)** | catálogo governado de workflows JSON; aliases e políticas; (UI no futuro) | serviço |
| **Engine (API)** | backend de execução *nosso* — runs governados, chaves/infra corporativas | nosso lado |
| **Harness local** | execução no ambiente do dev — chaves, MCP, skills e contexto locais | máquina do dev |

**Conceito-chave: execução híbrida.** Alguns steps rodam no **harness local** (precisam de
MCP/contexto/chaves do dev), outros no **engine** (governados, chaves corporativas). O
*split de execução* é o coração do design e o que o engine simplificado do MVP existe para validar.

## 5. Grounding / samples

- ✅ **POC `sdd-workflow.py` + `output_demo/`** — referência canônica do que um workflow
  precisa expressar. Do código, o schema JSON precisa cobrir, por step:
  `provider/model` (ou alias), `gate` (HITL: `requires_output_review`, `on_reject`,
  `max_retries`), `limits` (max_tokens, timeout, budget), `mcp`, `skills`, `hooks`,
  `inputs`, e o encadeamento (equivalente a `si.get_step_content("step")`).
- ✅ **Rascunho do JSON schema** — fornecido pelo usuário (2026-06-23). Ver §5.1 abaixo
  para o schema, o que ele resolve e as lacunas vs. POC a fechar no `/define`.

### 5.1 Schema JSON (rascunho do usuário) — reconciliação

```json
{
  "schema_version": 1,
  "kind": "workflow",
  "name": "sdd-padrao",
  "version": "1.0.0",
  "description": "Workflow padrão de Spec-Driven Development",
  "requirements": {
    "capabilities": ["tool_use", "extended_thinking", "mcp_use"],
    "min_context_tokens": 200000
  },
  "limits": {
    "per_call": { "max_context_tokens": 160000, "max_output_tokens": 16000, "on_exceed": "warning" },
    "per_step": { "max_iterations": 20, "max_cost_usd": 5, "on_exceed": "pause-confirm" },
    "per_run":  { "max_cost_usd": 20, "on_exceed": "stop" }
  },
  "inputs": { "story_id": null, "branch": null, "repo_name": null },
  "sensitive_inputs": { "token": null },
  "steps": [
    {
      "id": "context",
      "prompt": "Você coleta o contexto da story. Saída em Markdown.",
      "execution": "local",
      "gate": "none",
      "interaction": "ask",
      "uses": { "skills": ["senpai"], "mcps": ["github"] },
      "model": { "name": "sonnet", "extended_thinking": false, "effort": "high" },
      "inputs": ["story_id", "repo_name"],
      "outputs": ["context.md"],
      "checks": [
        { "name": "sensitive_content", "on_fail": "pause" },
        { "name": "language", "on_fail": "retry" }
      ]
    },
    {
      "id": "spec",
      "execution": "local",
      "gate": "hma",
      "interaction": "ask",
      "uses": { "skills": ["senpai"], "mcps": ["github"] },
      "model": { "name": "opus", "extended_thinking": true, "effort": "high" },
      "inputs": ["context.md"],
      "outputs": ["spec.md"],
      "checks": [
        { "name": "sensitive_content", "on_fail": "pause" },
        { "name": "language", "on_fail": "retry" }
      ]
    }
  ]
}
```

**O que o rascunho já trava (e qual decisão do brainstorm ele confirma):**
- `execution: "local"` por step → **split de execução é declarado no JSON** (resolve a pergunta em aberto #1).
- `model.name: "sonnet"/"opus"` sem campo `provider` → **aliases governados** (resolução alias→provider concreto mora no registry).
- `limits` em 3 níveis com `on_exceed: warning | pause-confirm | stop` → **budget com ação configurável no estouro**.
- `checks` declarativos (`sensitive_content`, `language`) → os **post-hooks da POC viram dado** (`_mask_pii`/PII e `_check_required_sections`).
- `sensitive_inputs` separado → secret handling explícito.
- Encadeamento por **artefato nomeado** (`outputs:[...]` → `inputs:[...]`) substitui `si.get_step_content()`.
- `requirements.capabilities` → base para resolver alias/fallback validando capacidade do provider.

**Lacunas vs. POC (fechar no `/define`):**
1. **Loop HITL reject→retry+feedback** sumiu — POC tinha `on_reject=retry` + `hitl_max_retries=3` + feedback reinjetado. `gate:"hma"` é binário e o retry está diluído em `per_step.max_iterations`. Precisa de gate estruturado (ex.: `gate:{type,on_reject,max_retries}`). **Recurso central da POC.**
2. **`prompt` ausente no step `spec`** — omissão ou deriva tudo da skill `senpai`? Confirmar.
3. **Enum de `execution`** — só `"local"` aparece; definir valores (`local | engine`?). Para o MVP validar o split, um workflow de teste precisa de ≥1 step `engine`.
4. **`gate:"hma"`** — definir o enum de gates (hma = homologação/aprovação manual?).
5. **Cache + compressão** (POC: `cache_system_prompt`, `system_prompt_blocks`, `CompressionManager`) — default do runtime ou campo no schema? Impacta custo.
6. **Catálogo de `checks`** — built-in vs. custom? Concern do registry.
7. **`model.timeout`** da POC sem equivalente (tem `effort`/`extended_thinking`). Minor.

## 6. Abordagens exploradas

### Abordagem A — Fatia vertical fina (workflow-as-data primeiro) ⭐ Selecionada
**Por quê:** prova a aposta central (JSON→Agno) ponta-a-ponta antes de investir em infra pesada.
**Prós:** valida o risco #1 cedo; schema amadurece antes de ter consumidores acoplados.
**Cons:** menos governança via UI no v1.
**Ajuste aplicado pelo usuário:** incluir **Engine API simplificado** (para validar o split de
execução) e **Registry como serviço** (não git+PR).

### Abordagem B — Plataforma primeiro (engine + portal cedo)
**Não escolhida:** infra pesada, lenta até o primeiro valor; projeta schema antes de provar o runtime → risco de retrabalho.

### Abordagem C — Dois trilhos em paralelo (runtime + registry-as-service)
**Não escolhida:** muitas peças móveis simultâneas; risco de integração e schema instável.

## 7. YAGNI — escopo do MVP

**No MVP:**
- Runtime que lê o **JSON schema** e monta o `Workflow` Agno dinamicamente *(aposta central)*
- **CLI** no terminal do dev
- **Harness local** (chaves/MCP/skills/contexto do dev)
- **Engine API simplificado** — objetivo único: **validar a dependência de execução** (split local ↔ engine)
- **Registry como serviço** — catálogo governado + **aliases de provider** governados
- **Relatório de custo local** por run (evolução do `run-log.md`)
- Workflow canônico de SDD como template; TL customiza overrides + adiciona steps/inputs

**Adiado para v2 (cortado do MVP, não do produto):**
- Portal web (UI de governança) — registry no MVP pode ser API + config, sem UI
- **Fallback automático** entre providers
- **Agregação central de custos** (dashboard por usuário/workflow/mês)
- **Enforcement de budget que aborta** — MVP só **reporta**; política configurável vem com o engine maduro

## 8. Rascunho de requisitos (para o `/define`)

**Funcionais**
- FR-1: Definir um workflow SDD como **JSON** (steps, modelo/alias, gate, limites, mcp, skills, hooks, inputs, encadeamento).
- FR-2: **Runtime** que valida o JSON e o executa sobre o Agno, reproduzindo as capacidades da POC (HITL, skills, MCP, guardrails, caching, persistência/resume).
- FR-3: **CLI** que lista workflows do catálogo e dispara um run no terminal do dev.
- FR-4: **Registry service** onde o TL publica/versiona workflows e define **aliases** de provider.
- FR-5: Partir de um **template canônico**; TL aplica overrides e adiciona steps/inputs extras.
- FR-6: **Engine API simplificado** que executa steps governados; runtime decide **o que roda no harness local vs. no engine** (split de execução).
- FR-7: **Relatório de custo local** por run (tokens, custo USD estimado, duração por step e total) — cross-provider.
- FR-8: Budget com **ação configurável no estouro** (continuar+reportar / abortar) — no MVP, modo *reportar*.

**Não-funcionais / restrições**
- NFR-1: **Agno** como motor de execução.
- NFR-2: Agnóstico de provider via **aliases governados** (Anthropic/OpenAI no MVP; arquitetura aberta a mais).
- NFR-3: Custo USD calculado pela plataforma (Agno não precifica Claude nativamente).
- NFR-4: Terminal-first; sem depender de IDE específica.

## 9. Perguntas em aberto (resolver no /define ou /design)

- ✅ ~~**Split de execução:** o que decide local vs. engine~~ → **resolvido pelo schema**: declarado por step em `execution`. Falta só definir o **enum** de valores (§5.1, lacuna #3).
- ✅ ~~**Schema JSON:** reconciliar com o rascunho~~ → **rascunho incorporado** em §5.1.
1. **Gate HITL estruturado:** restaurar `on_reject=retry` + `max_retries` + feedback reinjetado (§5.1, lacuna #1) — recurso central da POC ausente no rascunho.
2. **Formato do registry:** API + storage (qual?) no MVP; como versiona e autentica; onde moram os **aliases** e o **catálogo de `checks`**.
3. **Resolução de aliases:** como o runtime resolve `model.name` (alias) → provider/modelo concreto, validando `requirements.capabilities`.
4. **Identidade/chaves:** como o harness local usa chaves do dev e o engine usa chaves corporativas no mesmo run (ligado a `sensitive_inputs`).
5. **Cache/compressão:** default do runtime ou campo no schema (§5.1, lacuna #5) — impacta custo.
6. **Workflow de teste do split:** o MVP precisa de um workflow com ≥1 step `execution:"engine"` para exercitar o engine simplificado.

## 10. Próximo passo

```
/define .claude/sdd/features/BRAINSTORM_SDD_PLATFORM.md
```

Trazer o **rascunho do JSON** para a fase `/define` (item de grounding pendente).
