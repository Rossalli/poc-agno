# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A proof-of-concept SDD (Spec-Driven Development) pipeline built on [Agno](https://github.com/agno-agi/agno). It turns a product *história* (story) and a *constituição* (constitution) into a chain of Markdown artefacts, pausing for human review at the critical stages. Everything lives in a single file: `sdd-workflow.py`. Code comments and the README are in pt-BR; agent instructions and generated artefacts are in English.

## Commands

The project uses a virtualenv at `.venv` (Windows paths). There is no test suite, linter, or build step — the script *is* the deliverable.

```bash
# Install deps (no requirements.txt; install explicitly)
.venv\Scripts\pip install agno anthropic openai pygithub fastapi sqlalchemy mcp

# Run with two positional args (each is a GitHub URL or inline text)
.venv\Scripts\python sdd-workflow.py URL_OR_TEXT_HISTORIA URL_OR_TEXT_CONSTITUICAO

# Run interactively (prompts for each input via stdin)
.venv\Scripts\python sdd-workflow.py
```

To re-run cleanly, delete the whole `output/` directory between runs — it is recreated on import (the SqliteDb path requires the dir to exist).

## Required environment

Loaded from `.env` via `dotenv` with `override=True` (the `.env` wins over shell vars). See `.env_sample`.

- `ANTHROPIC_API_KEY` — required; all agents run on Claude.
- `OPENAI_API_KEY` — required; `CompressionManager` uses `gpt-4o-mini` to compress accumulated tool context.
- `GITHUB_ACCESS_TOKEN` — only for private repos / GitHub URL fetching.
- `GITHUB_MCP_COMMAND` or `GITHUB_MCP_URL` — optional; route the `context` step's GitHub reads through an MCP server instead of native `GithubTools`.

## Architecture

A five-step Agno `Workflow` (`sdd_workflow`), each step a custom `executor` function (not a bare agent) so it can read prior outputs via `si.get_step_content("step-name")` and write its own artefact file:

```
história + constituição
  → context     (no review)     → output/context.md
  → spec-business (HITL review)  → output/spec-b.md
  → spec-tech     (HITL review)  → output/spec-t.md
  → plan          (HITL review)  → output/plan.md
  → tasks       (no review)      → output/tasks.md
```

Per-step models (see README table): context/plan/tasks use `claude-sonnet-4-6`; spec-business and spec-tech use `claude-opus-4-8`.

### Key mechanisms (these are the non-obvious parts that span the file)

- **HITL via Agno's native `requires_output_review`.** The `_HITL` dict (`requires_output_review=True, on_reject=OnReject.retry, hitl_max_retries=3`) is spread onto the spec/plan steps. The step *executes first*, produces the artefact, then the workflow pauses (`RunStatus.paused`) so the reviewer sees real output (post-execution review — not `requires_confirmation`, which pauses *before* running). The pause/resume loop is `_run_workflow()` in `__main__`: it walks `result.active_step_requirements`, calls `_prompt_reviewer` (stdin: `[a]`pprove / `[r]`eject+feedback / `[q]`uit), then `req.confirm()` or `req.reject(feedback=...)`, and resumes via `acontinue_run`. Rejection feedback reaches the executor as `si.additional_data["rejection_feedback"]` and is appended to the prompt.

- **State persistence.** `db=SqliteDb(output/sdd_state.db)` persists paused runs, so a crashed/closed run can be resumed by run_id without re-running approved steps.

- **Async entry point because of MCP.** The whole pipeline runs under `asyncio.run` / `arun` / `acontinue_run` solely because the `context` step may use `MCPTools` (an async context manager Agno connects/disconnects around `arun`). The other executors are synchronous — Agno mixes sync/async under `arun` fine.

- **Prompt caching of stable content.** `_claude_model` sets `cache_system_prompt=True`. Large stable inputs (context, business spec) are injected as a cacheable Anthropic system block via `_SYS_BLOCKS` + `_cached_block_factory` rather than the user prompt — the discount only materialises on HITL re-runs (reject→regenerate within ~5 min), not a first clean pass.

- **PII protection (context step only, two layers):** `PIIDetectionGuardrail(mask_pii=True)` as a pre-hook masks the *input*; `_mask_pii` regex masks the *output* after generation.

- **Post-hooks on every agent run:** `_log_run` (appends tokens/cost/duration/preview to `output/run-log.md` and to `_run_metrics` for the final table; cost is estimated from `_ANTHROPIC_PRICING` because Agno doesn't price Claude) and `_check_required_sections` (warns in the log if expected sections are missing — accepts EN+pt-BR synonyms; non-blocking).

- **Output cleanup:** `_strip_preamble` drops any chain-of-thought before the first `# H1`, so artefacts start at the real heading.

### Skills

`skills/spec-quality/` is an Agno LocalSkill. The spec agents are instructed to call `get_skill_reference('spec-quality', '<business|tech>-checklist.md')` before generating, loading required sections and quality gates. When adding a new spec stage, add its checklist under `skills/spec-quality/references/`.

## Extending the pipeline

Add a new `Step(name=..., executor=...)` to `sdd_workflow.steps`. Follow the existing executor shape: read upstream via `si.get_step_content(...)`, read optional `rejection_feedback`, call the agent, guard against `RunStatus.error`/empty content (raise `RuntimeError` to abort), `_strip_preamble`, `_write`. Spread `**_HITL` onto the step if it needs human review, and add its artefact filename to `_STEP_ARTIFACT` so the reviewer prompt can point at the file.

## Reference material

- `poc-report.md` (pt-BR) — the authoritative account of the POC: which Agno features are used (HITL, persistence, skills, MCP, guardrails, caching, …), which exist but are deliberately not used (`Condition`/`Loop`/`Router`/`Parallel`, agent-as-judge, eval, RAG, memory, structured outputs, Teams, AgentOS, tracing), and which behaviours were hand-rolled because Agno has no native equivalent (USD cost for Claude, the consolidated metrics table, CoT stripping, output-side PII, the CLI reviewer UX). Read this before proposing a "native" replacement for hand-rolled code — the trade-off is usually already documented here.
- `output_demo/` — a committed end-to-end run (context.md, spec-b.md, spec-t.md, plan.md, tasks.md, run-log.md) showing exactly what each step produces; useful as a format reference and a regression baseline.
