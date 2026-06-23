# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository layout

Two parts, one git repo:

- **`packages/` — the SDD Platform (primary, active codebase).** Workflows as **data** (JSON) executed
  by a generic runtime over [Agno](https://github.com/agno-agi/agno), with hybrid local/engine execution
  and role-based governance. This is where new work happens. See `README.md` (overview) and `demo.md`
  (live runbook). Design history in `.claude/sdd/archive/SDD_PLATFORM/`.
- **`poc/` — the original proof-of-concept (reference, frozen).** A single-file hardcoded SDD pipeline
  (`poc/sdd-workflow.py`) that the platform evolved from. Kept for parity reference, not for new features.

`skills/spec-quality/` is at the repo root and **shared** by both (the platform's `run_step` and the POC
both load `skills/`). Don't move it under `poc/`.

---

## Platform (`packages/`)

### Commands

```bash
.venv\Scripts\python -m pip install -e .     # cria o comando `sdd`, dispensa PYTHONPATH
.venv\Scripts\python -m pytest -q            # 39 testes (unit + integração)
.venv\Scripts\python -m ruff check packages tests scripts
.venv\Scripts\python scripts\smoke_e2e.py    # sobe registry+engine, exercita SC-1/2/3 ao vivo

# CLI (após install editável)
.venv\Scripts\sdd validate examples\sdd-padrao.json
.venv\Scripts\sdd run examples\sdd-padrao.json --story-id X --non-interactive
.venv\Scripts\python -m uvicorn sdd_registry.app:app --port 8001
.venv\Scripts\python -m uvicorn sdd_engine.app:app --port 8002
```

Single test: `pytest tests/test_loader.py::test_hma_compat_normalizes_to_review`.

### Architecture (big picture)

The central bet: a workflow is a **JSON** (`schemas/workflow.schema.json`) interpreted by a generic runtime
that builds an Agno `Workflow` dynamically — the pipeline is data, not code.

- **`sdd_core`** — shared runtime. `models`+`loader` (JSON Schema + Pydantic; `gate:"hma"` compat),
  `resolver`+`env_profile` (alias→model resolved *late, per execution environment* — ADR-9),
  `interaction` (ask/auto/fail policy — ADR-10), `checks`/`cost`/`run_step`/`dispatch`/`builder`/`hitl`/
  `report`/`secrets`/`identity`.
- **`sdd_cli`** — dev terminal client (`validate`/`list`/`run`), HITL loop, cost report.
- **`sdd_registry`** — FastAPI: platform publishes base; tech lead enables + overlays; `merge` + `/resolved`.
- **`sdd_engine`** — simplified FastAPI executing `execution:"engine"` steps server-side.

Non-obvious invariants (these span multiple files):
- **One shared execution unit (ADR-7):** both CLI (local steps) and engine (engine steps) call the *same*
  `sdd_core.run_step` — local and remote execution can't drift.
- **Execution split is per-step** (`execution: "local"|"engine"`); the Agno `Workflow` orchestrates on the
  dev side and the split lives inside the step executor (`builder.make_executor`).
- **Governance is server-side:** the registry returns a fully merged+validated workflow; a step `engine`
  may **not** depend on `sensitive_inputs` (enforced in `loader`, ADR-4).
- **Cost is estimated by us** (`cost.PRICING`), Agno doesn't price Claude. Budget gates honor `on_exceed`.
- **`.env` is loaded** by the CLI and engine entrypoints (`load_dotenv(override=True)`); needs a valid
  `ANTHROPIC_API_KEY` (the `sk-ant-...` placeholder yields 401).

The full design + 11 ADRs (including the self-review v2 findings) live in
`.claude/sdd/archive/SDD_PLATFORM/DESIGN_SDD_PLATFORM.md`.

---

## POC (`poc/sdd-workflow.py`) — reference

A proof-of-concept SDD pipeline on Agno: a *história* (story) + *constituição* (constitution) → a chain of
Markdown artefacts, pausing for human review at the spec/plan stages. Everything lives in one file. Code
comments are pt-BR; agent instructions and artefacts are English.

### Running the POC

No test suite — the script is the deliverable. Run from the repo root (paths `skills/`, `output/` are
relative to CWD):

```bash
.venv\Scripts\python poc\sdd-workflow.py URL_OR_TEXT_HISTORIA URL_OR_TEXT_CONSTITUICAO
.venv\Scripts\python poc\sdd-workflow.py        # modo interativo (stdin)
```

Env: `ANTHROPIC_API_KEY` (required), `OPENAI_API_KEY` (CompressionManager / gpt-4o-mini), optional
`GITHUB_ACCESS_TOKEN` / `GITHUB_MCP_COMMAND` / `GITHUB_MCP_URL`.

### POC mechanisms (the non-obvious parts)

- **HITL via Agno `requires_output_review`** (`_HITL` dict): the step executes, produces the artefact, then
  the workflow pauses (post-execution review — not `requires_confirmation`). The `__main__` loop reads the
  reviewer decision (a/r/q) and resolves via `confirm()`/`reject(feedback=...)`; feedback returns as
  `si.additional_data["rejection_feedback"]`.
- **Async entry point only because of MCP** (`context` step may use `MCPTools`, an async context manager).
- **Prompt caching of stable content** via `cache_system_prompt` + `system_prompt_blocks` (`_SYS_BLOCKS`).
- **Two-layer PII** (input guardrail + output regex `_mask_pii`); **`_strip_preamble`** drops CoT before the
  first H1; **post-hooks** `_log_run` (+ cost estimate) and `_check_required_sections` (EN+pt-BR synonyms).

### POC reference material

- `poc/poc-report.md` — authoritative account of which Agno features the POC uses, which it deliberately
  doesn't, and what was hand-rolled because Agno has no equivalent. Read before proposing a "native"
  replacement for hand-rolled code.
- `poc/output_demo/` — a committed end-to-end run (context/spec-b/spec-t/plan/tasks + run-log) showing what
  each step produces; format reference and regression baseline.
