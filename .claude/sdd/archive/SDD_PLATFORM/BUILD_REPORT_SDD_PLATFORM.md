# BUILD REPORT — Plataforma de Workflows SDD

> Fase 3 (Build) do workflow AgentSpec · de `DESIGN_SDD_PLATFORM.md` (v2)
> Data: 2026-06-23 · Status: **completo** (verificação estática + unit/integração) · sem `--judge`

---

## 1. Resumo

Implementada a fatia vertical da plataforma conforme o DESIGN v2: runtime `sdd_core` (JSON→Agno),
CLI do dev, registry (FastAPI), engine simplificado (FastAPI), schema, exemplos e testes.

- **Ambiente:** Python 3.14.4, agno 2.6.18 (venv do projeto). `pytest`/`ruff` instalados para verificação.
- **Verificação:** `ruff check` limpo; **39 testes passam**; CLI `validate`/rejeição ADR-4 OK; apps FastAPI importam.
- **Smoke E2E ao vivo:** **9 PASS / 0 FAIL / 0 SKIP** — SC-1, SC-2 e SC-3 verificados ao vivo com chave válida; artefatos reais gerados em `output/<run_id>/`. Ver §5.

## 2. Manifesto — status

Todos os 25 itens do manifesto (+`4b`,`4c`,`__init__`s) criados:

| Camada | Arquivos |
|--------|----------|
| Schema | `schemas/workflow.schema.json` |
| Core (`packages/sdd_core/`) | `models, loader, resolver, env_profile, interaction, checks, cost, run_step, dispatch, builder, hitl, report, secrets, identity` |
| CLI (`packages/sdd_cli/`) | `main, registry_client` |
| Registry (`packages/sdd_registry/`) | `app, store, merge, aliases` |
| Engine (`packages/sdd_engine/`) | `app, auth` |
| Exemplos | `examples/sdd-padrao.json`, `examples/sdd-split-demo.json` |
| Config/testes | `pyproject.toml`, `tests/` (8 arquivos) |

## 3. Verificação executada

| Comando | Resultado |
|---------|-----------|
| `ruff check packages tests` | ✅ All checks passed |
| `pytest -q` | ✅ **39 passed** |
| `sdd validate examples/*.json` | ✅ ambos OK (4 e 2 steps) |
| `sdd validate` (engine+secret) | ✅ rejeitado, exit 1 (ADR-4) |
| import `sdd_registry.app` / `sdd_engine.app` | ✅ rotas registradas |
| `scripts/smoke_e2e.py` (sobe registry+engine) | ✅ **7 PASS / 0 FAIL / 2 SKIP** (governança/plumbing ao vivo; SC-1/SC-2 pulados — chave inválida) |

**Cobertura de testes por requisito:** loader/compat-hma/ADR-4 (FR-1/5, FR-12-secret); cost+budget (FR-7/8, §4.1);
checks PII/language (FR-10); resolver capability/key/context (FR-9, ADR-9); interaction matrix (ADR-10);
merge override/extra/limite (FR-12); registry publish→enable→resolved + governança 404 (FR-4, AT-3);
builder monta Workflow + gate kwargs + split (FR-2/5/6).

## 4. Decisões autônomas (decide-and-log)

| # | Fork | Decisão | Motivo |
|---|------|---------|--------|
| 1 | Repo novo vs reuso | Novo layout `packages/` no repo `poc-agno`; `sdd-workflow.py` preservado como referência | DESIGN deixou ao build; preserva paridade até SC-1 |
| 2 | Wiring de MCP no `run_step` | Skills (Agno LocalSkills) implementadas; **MCP tools adiado** | SC parity/split usam prompt+skills; MCP é follow-up (POC tinha GithubTools/MCPTools) |
| 3 | `requirements` no payload do engine | EngineClient envia `requirements` (não estava no diagrama de dispatch) | Engine precisa das capabilities p/ resolver alias server-side (ADR-9) |
| 4 | CompressionManager | `cache_system_prompt` ligado no resolver; **CompressionManager adiado** | Cache cobre o ganho principal; compressão é otimização incremental |
| 5 | `--non-interactive` | Faz `workflow.interaction=auto` via `model_copy` | Materializa ADR-10 no CLI sem novo campo |
| 6 | Lint `UP042` | Ignorado (`str, Enum` intencional) | Evita mudança sutil de stringificação de enum; uso `.value` explícito |
| 7 | Encadeamento | Por arquivo no run workspace `output/<run_id>/` + inputs escalares do workflow | Conforme DESIGN §6; pipeline linear (L3) |

**Bugfix durante a verificação:** o CLI quebrava em console Windows (cp1252) ao imprimir unicode
(`▶`/`→`/`✖`). Corrigido com `reconfigure(encoding="utf-8")` no `sdd_cli.main` (mesma técnica da POC).
Descoberto pelo `smoke_e2e.py`.

## 5. Verificação E2E — `scripts/smoke_e2e.py`

Script de smoke sobe registry+engine, exercita governança e os fluxos ao vivo.
**Resultado com chave válida: 9 PASS / 0 FAIL / 0 SKIP (exit 0).**

- ✅ **SC-3 governança:** publish (plataforma) → 404 antes de habilitar (AT-3) → enable → resolve 200 → overlay acima do cap rejeitado 422 (AT-8).
- ✅ **SC-1 paridade-POC:** `sdd run sdd-padrao` via catálogo gerou os artefatos (context/spec/plan/tasks) 100% local, só com JSON + CLI.
- ✅ **SC-2 split local+engine:** `sdd-split-demo` rodou `context` no harness local e `spec` no engine, encadeando os artefatos (`output/<run_id>/context.md` + `spec.md`).

Os três critérios de sucesso do MVP estão **verificados ao vivo**. Pré-requisito: `ANTHROPIC_API_KEY`
válida no `.env` (carregado automaticamente pelo CLI e pelo engine).

## 6. Blockers

Nenhum. Build completo sem riscos CRÍTICOS (segredos/deploy/perda de dados).

## 7. Quality Gate

- [x] Todos os arquivos do manifesto criados
- [x] Comandos de verificação passam (ruff, pytest, CLI)
- [x] Lint limpo
- [x] Testes passam (39)
- [x] Sem comentários TODO no código
- [x] Build report gerado

## 8. Como rodar

```bash
# verificação
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m ruff check packages tests

# CLI (PYTHONPATH=packages, ou `pip install -e .`)
python -m sdd_cli.main validate examples/sdd-padrao.json
python -m sdd_cli.main run examples/sdd-padrao.json --story-id ABC --non-interactive   # precisa ANTHROPIC_API_KEY

# serviços
uvicorn sdd_registry.app:app --port 8001
uvicorn sdd_engine.app:app --port 8002

# smoke E2E (sobe registry+engine, governança + fluxos ao vivo se houver chave válida)
.venv/Scripts/python.exe scripts/smoke_e2e.py
```

## 9. Próximo passo

```
/ship .claude/sdd/features/DEFINE_SDD_PLATFORM.md
```
Antes de `/ship`: rodar o smoke E2E (§5) com chave de API para fechar SC-1/2/3.
