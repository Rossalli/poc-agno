# poc-agno — SDD Workflow

Pipeline de SDD usando [Agno](https://github.com/agno-agi/agno). Transforma uma história de produto e uma constituição em um conjunto completo de artefatos Markdown, com revisão humana nos pontos críticos.

```
história + constituição
        │
        ▼
  ┌─────────────┐
  │   context   │  sem revisão → context.md
  └──────┬──────┘
         │
         ▼
  ┌──────────────────┐
  │  spec-business   │  revisão humana → spec-b.md
  └────────┬─────────┘
           │
           ▼
  ┌──────────────┐
  │  spec-tech   │  revisão humana → spec-t.md
  └──────┬───────┘
         │
         ▼
  ┌───────────┐
  │   plan    │  revisão humana → plan.md
  └─────┬─────┘
        │
        ▼
  ┌───────────┐
  │   tasks   │  sem revisão → tasks.md
  └───────────┘
```

## Artefatos gerados

| Arquivo | Conteúdo |
|---------|----------|
| `output/context.md` | Contexto consolidado: propósito, usuários, constraints, domínio |
| `output/spec-b.md` | Especificação de negócio: objetivos, requisitos, edge cases |
| `output/spec-t.md` | Especificação técnica: arquitetura, APIs, stack, segurança |
| `output/plan.md` | Plano de implementação por milestones com critérios de teste |
| `output/tasks.md` | Checklist de tasks atômicas (1–4 h cada) agrupadas por milestone |
| `output/run-log.md` | Log de auditoria: tokens, duração e custo por agente/run |

## Pré-requisitos

- Python 3.10+
- Virtualenv em `.venv`

```bash
.venv\Scripts\pip install agno anthropic openai pygithub fastapi sqlalchemy mcp
```

## Variáveis de ambiente

| Variável | Obrigatória | Descrição |
|----------|------------|-----------|
| `ANTHROPIC_API_KEY` | Sim | Usado por todos os agentes (Claude) |
| `OPENAI_API_KEY` | Sim | Usado pelo `CompressionManager` (gpt-4o-mini) |
| `GITHUB_ACCESS_TOKEN` | Só para repos privados | Lido pelo `GithubTools` e repassado ao servidor MCP do GitHub |
| `GITHUB_MCP_COMMAND` | Não | Servidor GitHub MCP local via stdio (ex.: `npx -y @modelcontextprotocol/server-github`) |
| `GITHUB_MCP_URL` | Não | Servidor GitHub MCP remoto (HTTP); token enviado como `Authorization: Bearer` |

## Uso

### Dois argumentos posicionais (URL ou texto)

```bash
.venv\Scripts\python sdd-workflow.py \
  https://github.com/org/repo/blob/main/historia.md \
  https://github.com/org/repo/blob/main/constituicao.md
```

Cada argumento pode ser uma URL do GitHub ou texto inline:

```bash
.venv\Scripts\python sdd-workflow.py \
  https://github.com/org/repo/blob/main/historia.md \
  "A constituição define que o sistema deve ser cloud-native..."
```

### Modo interativo

```bash
.venv\Scripts\python sdd-workflow.py
# Solicita história e constituição separadamente via stdin
```

## Modelos utilizados

| Step | Modelo | Motivo |
|------|--------|--------|
| context | `claude-sonnet-4-6` | Síntese de documentos longos; lida bem com GitHub URLs via GithubTools |
| spec-business | `claude-opus-4-8` | Maior capacidade de raciocínio analítico para specs completas |
| spec-tech | `claude-opus-4-8` | Maior capacidade para arquitetura e decisões técnicas |
| plan | `claude-sonnet-4-6` | Boa decomposição estruturada a custo menor que Opus |
| tasks | `claude-sonnet-4-6` | Geração eficiente de checklists granulares |
| compressão | `gpt-4o-mini` (OpenAI) | Modelo barato exclusivo para comprimir contexto acumulado |

## GitHub via MCP (opcional)

Por padrão o step `context` usa o `GithubTools` nativo para buscar a história e a
constituição. Alternativamente, ele pode usar um **servidor MCP do GitHub** — basta
definir **uma** das env vars abaixo; sem elas, cai no `GithubTools`.

```bash
# opção A — servidor local via stdio (requer Node/npx)
GITHUB_MCP_COMMAND=npx -y @modelcontextprotocol/server-github

# opção B — servidor remoto via HTTP (token vai como Authorization: Bearer)
GITHUB_MCP_URL=https://seu-servidor-mcp/endpoint
```

O `GITHUB_ACCESS_TOKEN` é repassado ao servidor (como `GITHUB_PERSONAL_ACCESS_TOKEN`
no stdio, ou header `Bearer` no HTTP).

**Implicação técnica:** o `MCPTools` é passado direto na lista de `tools` do agente
de context. O Agno gerencia o ciclo de vida nativamente — conecta o servidor MCP
antes do `arun()` (`connect_mcp_tools`) e desconecta depois — sem `async with`
manual. Por isso o `context_executor` é `async` e o pipeline roda via
`arun`/`acontinue_run` (`asyncio.run` no entrypoint). Os demais executors continuam
síncronos — o Agno mistura sync/async sob `arun` sem problema.

## Skills

O workflow usa a skill `spec-quality` (em `skills/spec-quality/`) para guiar os agentes de spec. Antes de gerar cada especificação, o agente carrega o checklist correspondente via `get_skill_reference`:

```
skills/
└── spec-quality/
    ├── SKILL.md                           # instruções e regras de qualidade
    └── references/
        ├── business-checklist.md          # seções obrigatórias + quality gates para spec-b
        └── tech-checklist.md              # seções obrigatórias + quality gates para spec-t
```

## Post hooks

Após cada run de agente, dois hooks executam automaticamente:

| Hook | O que faz |
|------|-----------|
| `_log_run` | Grava tokens, duração, custo e preview do output em `output/run-log.md` |
| `_check_required_sections` | Verifica se as seções obrigatórias estão presentes; alerta no log se faltar alguma |

## Revisão humana (HITL)

Os steps **spec-business**, **spec-tech** e **plan** pausam após gerar o artefato e aguardam aprovação via terminal:

```
[REVISAO] 'spec-business' gerou: C:\...\output\spec-b.md
  Abra o arquivo, revise e escolha:
  [a] Aprovar e continuar
  [r] Rejeitar e fornecer feedback (regenera)
  [q] Cancelar o workflow
```

- **Aprovar** (`a`) → `req.confirm()`; avança para o próximo step
- **Rejeitar + feedback** (`r`) → `req.reject(feedback=...)`; o step é re-executado com o feedback incorporado ao prompt (até `hitl_max_retries=3`)
- **Cancelar** (`q`) → cancela o workflow imediatamente

O HITL usa o **mecanismo nativo do Agno**: cada step crítico é declarado com
`requires_output_review=True, on_reject=OnReject.retry`. O step **executa**, gera o
artefato e só então o workflow pausa (`RunStatus.paused`) com o output disponível
para revisão (*post-execution review*). O laço no `__main__` inspeciona
`result.active_step_requirements`, filtra os que precisam de revisão
(`req.needs_output_review`), lê a decisão e chama `confirm()`/`reject(feedback=...)`,
retomando com `workflow.continue_run(result)`. O feedback de rejeição chega ao
executor via `si.additional_data["rejection_feedback"]`.

> Esse fluxo de pause/resume funciona em **CLI/código puro** — não requer o Agno
> Playground.
>
> Distinção importante: `requires_output_review` pausa **depois** de executar (o
> revisor vê o artefato). `requires_confirmation` pausa **antes** ("quer rodar este
> step?") — não serve aqui. A POC usa o primeiro.

### Persistência de estado (resume)

O `Workflow` usa `db=SqliteDb(db_file="output/sdd_state.db")`. O estado de cada run
(incluindo pausas de HITL e steps já aprovados) é persistido. Isso permite retomar
um run pausado por `run_id`/`session_id` via `continue_run(...)` após uma falha ou
fechamento do processo, sem re-executar os steps já concluídos.

## Proteção de dados (PII)

O step `context` aplica duas camadas de proteção antes de escrever `context.md`:

1. **`PIIDetectionGuardrail(mask_pii=True)`** — mascara dados sensíveis no *input* antes de enviar ao LLM
2. **Regex pós-geração** (`_mask_pii`) — varre o *output* do LLM e mascara e-mails, telefones e cartões remanescentes

## Estrutura do projeto

```
poc-agno/
├── sdd-workflow.py            # pipeline principal
├── poc-report.md       # relatório da POC
├── skills/
│   └── spec-quality/
│       ├── SKILL.md
│       └── references/
│           ├── business-checklist.md
│           └── tech-checklist.md
├── output/                    # artefatos gerados (criado automaticamente)
│   ├── context.md
│   ├── spec-b.md
│   ├── spec-t.md
│   ├── plan.md
│   ├── tasks.md
│   └── run-log.md
└── .venv/
```
