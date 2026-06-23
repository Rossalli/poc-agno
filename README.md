# Plataforma de Workflows SDD

> Workflows de **Spec-Driven Development** como **dado** (JSON), executados por um runtime genérico
> sobre o [Agno](https://github.com/agno-agi/agno). Dev roda no terminal; tech lead governa o catálogo
> do time; agnóstico de provider; com visão de custo. **Status: MVP** (fatia vertical).

Evolução da POC `poc/sdd-workflow.py` (que permanece no repo como referência — ver [poc/README.md](poc/README.md)).
O salto: o pipeline deixa de ser código hardcoded e passa a ser um **JSON** interpretado em runtime.

---

## Conceito e papéis

| Papel | Faz | Não faz |
|-------|-----|---------|
| **Time de plataforma** | autora e **publica** workflows base no registry | — |
| **Tech lead** | **seleciona/habilita** workflows para o time e **customiza** (overlay: overrides + steps/inputs extras, dentro de limites) | **não publica** base |
| **Desenvolvedor** | **roda** no terminal os workflows do catálogo do time; vê o custo | rodar o que não está no catálogo |

## Arquitetura

```
 Plataforma ─publish─►  REGISTRY (serviço)  ◄─enable/overlay─ Tech Lead
                              │ workflow resolvido (base+overlay, restrições)
                              ▼
 Dev ── sdd run ──►   CLI  ──Agno Workflow──►  por step, conforme `execution`:
                                               • local  → harness do dev (chaves/MCP/skills)
                                               • engine → ENGINE API (chaves corporativas)
```

Os quatro componentes vivem em `packages/`: **`sdd_core`** (runtime compartilhado), **`sdd_cli`**,
**`sdd_registry`**, **`sdd_engine`**. Detalhes de design em `.claude/sdd/features/DESIGN_SDD_PLATFORM.md`.

## Instalação

```bash
python -m venv .venv
.venv/Scripts/pip install -e .          # instala deps + o comando `sdd`
# (Windows sem install editável: prefixe os comandos com PYTHONPATH=packages)
```

Requer Python ≥ 3.11. Dependências: agno, anthropic, openai, pydantic, jsonschema, fastapi, httpx, typer, uvicorn.

## Variáveis de ambiente

| Variável | Para quê |
|----------|----------|
| `ANTHROPIC_API_KEY` | provider Anthropic (resolvido de aliases como `opus`/`sonnet`) |
| `OPENAI_API_KEY` | provider OpenAI (alias `sonnet` pode cair em `gpt-4o`) |
| `SDD_REGISTRY_URL` | URL do registry (default `http://localhost:8001`) |
| `SDD_TEAM` | time do dev (catálogo) — default `default` |
| `SDD_DEV_ID`, `SDD_TOKEN` | identidade/auth do dev (M4) |
| `SDD_ENGINE_URL` | URL do engine, p/ steps `execution:"engine"` |
| `SDD_ENGINE_TOKEN` | (engine) exige `Authorization: Bearer` se definido |
| `SDD_REGISTRY_DB` | (registry) caminho do SQLite — default `registry.db` |

## CLI

```bash
sdd validate <arquivo.json>        # valida um workflow contra o schema + regras de runtime
sdd list                           # lista o catálogo habilitado para o time (via registry)
sdd run <nome|arquivo.json> [opções]
```

`run` aceita um **nome** (busca o resolvido no registry) ou um **caminho de arquivo** (roda local, sem registry).

Opções de `run`: `--story-id`, `--repo-name`, `--branch` (inputs do workflow), `--engine-url`
(steps engine), `--non-interactive` (força `interaction=auto`, sem TTY — para CI).

```bash
# roda um arquivo local, sem servidores (todos os steps 'local'):
sdd run examples/sdd-padrao.json --story-id ABC-123

# roda do catálogo do time, não-interativo:
SDD_REGISTRY_URL=http://localhost:8001 SDD_TEAM=squad-a sdd run sdd-padrao --story-id ABC-123 --non-interactive
```

Artefatos de cada run vão para `output/<run_id>/` (ex.: `context.md`, `spec.md`, …) e o CLI imprime
uma tabela de custo por step ao final.

## O workflow JSON

Contrato em `schemas/workflow.schema.json`. Campos principais:

```jsonc
{
  "schema_version": 1, "kind": "workflow", "name": "sdd-padrao", "version": "1.0.0",
  "interaction": "ask",                       // ask | auto | fail (política de pausa, ADR-10)
  "requirements": { "capabilities": ["tool_use"], "min_context_tokens": 0 },
  "limits": {                                  // budget; on_exceed: warning | pause-confirm | stop
    "per_step": { "max_cost_usd": 5, "on_exceed": "warning" },
    "per_run":  { "max_cost_usd": 20, "on_exceed": "stop" }
  },
  "inputs": { "story_id": null, "repo_name": null },
  "sensitive_inputs": { "token": null },       // segredos — NÃO podem ir a steps 'engine'
  "steps": [
    {
      "id": "spec",
      "prompt": "…",                           // opcional se houver uses.skills
      "execution": "local",                    // local | engine
      "gate": { "type": "review", "on_reject": "retry", "max_retries": 3 },  // ou "none" / "hma"
      "uses": { "skills": ["spec-quality"], "mcps": [] },
      "model": { "name": "opus", "extended_thinking": true, "effort": "high" },  // name = alias
      "inputs": ["context.md"],                // encadeia por artefato nomeado
      "outputs": ["spec.md"],
      "checks": [ { "name": "language", "on_fail": "retry", "max_retries": 1 } ]
    }
  ]
}
```

Notas:
- **`model.name` é um alias** (`opus`, `sonnet`, `haiku`) — resolvido para um provider/modelo concreto
  **no ambiente de execução** (ADR-9), validando `capabilities`/`min_context_tokens`.
- **`gate`** aceita `"none"`, `"hma"` (compat → review) ou o objeto estruturado (loop reject→retry+feedback).
- **`checks`** built-in: `sensitive_content` (PII) e `language` (artefato deve começar em heading Markdown).
- **`execution:"engine"`** roda o step no engine; um step engine **não pode** depender de `sensitive_inputs`.

## Governança (registry)

```bash
uvicorn sdd_registry.app:app --port 8001
```

| Ação | Quem | Endpoint |
|------|------|----------|
| publicar base | plataforma | `POST /workflows` |
| habilitar p/ time | tech lead | `POST /teams/{team}/workflows/{name}/enable` |
| customizar (overlay) | tech lead | `PUT /teams/{team}/workflows/{name}/overlay` |
| listar catálogo | dev/CLI | `GET /teams/{team}/workflows` |
| obter resolvido | dev/CLI | `GET /teams/{team}/workflows/{name}/resolved` |

`/resolved` devolve **404** se o workflow não estiver habilitado para o time (o dev só roda o catálogo).
O **overlay** do TL pode sobrescrever `model`/`gate`/`limits` e adicionar steps/inputs, mas **não pode
exceder** os caps de budget da base (validado na gravação e no resolve).

## Execução híbrida (split local/engine)

```bash
uvicorn sdd_engine.app:app --port 8002      # engine com chaves corporativas no ambiente
sdd run examples/sdd-split-demo.json --engine-url http://localhost:8002 --non-interactive
```

O CLI orquestra o Agno; cada step despacha conforme `execution`. Steps `local` rodam no harness do dev
(chaves/MCP/skills locais); steps `engine` vão ao engine, que executa **o mesmo runtime** com chaves
corporativas. Artefatos trafegam no payload (MVP).

## Custo e budget

A plataforma calcula custo em USD (o Agno não precifica Claude). Cada step reporta tokens/custo/duração;
o CLI imprime a tabela ao final. Os limites `per_call`/`per_step`/`per_run` têm ação configurável no
estouro (`warning` reporta, `pause-confirm` pede confirmação, `stop` encerra). **Toda re-execução**
(retry de gate/check) acumula custo.

## Exemplos

| Arquivo | Demonstra |
|---------|-----------|
| `examples/sdd-padrao.json` | pipeline SDD completo (context→spec→plan→tasks), 100% local, gates de revisão |
| `examples/sdd-split-demo.json` | split de execução: `context` local + `spec` no engine |

## Testes e smoke E2E

```bash
.venv/Scripts/python.exe -m pytest -q          # unidades + integração (registry/builder)
.venv/Scripts/python.exe -m ruff check packages tests scripts
.venv/Scripts/python.exe scripts/smoke_e2e.py  # sobe registry+engine, exercita SC-1/2/3
```

O smoke verifica governança ao vivo sempre; os fluxos com LLM (SC-1/SC-2) rodam só com
`ANTHROPIC_API_KEY` **válida** (senão são marcados SKIP, não FAIL).

## Limitações do MVP (evolução futura)

- **Sem versionamento** de workflow — uma versão corrente por workflow (ADR-11).
- **Sem fallback** automático entre providers (aliases já desacoplam; fallback é v2).
- **Sem portal web** — governança via API do registry.
- **Sem agregação central de custos** (dashboard) — custo é por-run local.
- **Engine stateless por step** — resume re-executa o step engine pendente.
- **MCP no `run_step`** ainda não conectado (skills sim); **CompressionManager** adiado (cache ligado).
