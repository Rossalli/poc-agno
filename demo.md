# Demo — Plataforma de Workflows SDD

Roteiro passo a passo para apresentar a plataforma ao vivo. Mostra cada capacidade na ordem:
**validação → run local → governança → split local/engine → human-in-the-loop → custo**.

Comandos em **PowerShell** (shell principal). Rode tudo a partir da raiz do repo
(`C:\Users\brbro\github\poc-agno`). Equivalentes em bash/git-bash entre parênteses quando relevante.

---

## Pré-requisitos (antes da plateia)

```powershell
cd C:\Users\brbro\github\poc-agno

# 1) Instala a plataforma no venv (cria o comando `sdd` e torna os pacotes importáveis).
#    Só precisa rodar uma vez.
.venv\Scripts\python.exe -m pip install -e .

# 2) O .env precisa ter uma ANTHROPIC_API_KEY VÁLIDA (não o placeholder "sk-ant-...").
#    A plataforma carrega o .env automaticamente (CLI e engine).

# 3) Sanity check:
.venv\Scripts\python.exe -m pytest -q          # deve dar "39 passed"
```

> **Rede de segurança:** se algo travar ao vivo, este comando roda tudo de uma vez e mostra **9 PASS**:
> ```powershell
> .venv\Scripts\python.exe scripts\smoke_e2e.py
> ```

---

## Setup — 3 terminais

Em **cada** terminal: `cd C:\Users\brbro\github\poc-agno` (após o `pip install -e .` não precisa de `PYTHONPATH`).

**Terminal 1 — Registry** (deixe rodando):
```powershell
.venv\Scripts\python.exe -m uvicorn sdd_registry.app:app --port 8001
```

**Terminal 2 — Engine** (deixe rodando):
```powershell
.venv\Scripts\python.exe -m uvicorn sdd_engine.app:app --port 8002
```

**Terminal 3 — Driver da demo** (onde você digita o roteiro). Defina o time:
```powershell
$env:SDD_REGISTRY_URL="http://localhost:8001"
$env:SDD_TEAM="demo-squad"
```

> Dica: para digitar só `sdd ...` (sem o `.venv\Scripts\` na frente), ative o venv no Terminal 3:
> `.venv\Scripts\Activate.ps1` — depois os comandos abaixo viram `sdd run ...`, `uvicorn ...`.

---

## Roteiro (Terminal 3)

### 1. O workflow é dado, validado por schema

```powershell
.venv\Scripts\sdd.exe validate examples\sdd-padrao.json
```

🎤 *"O workflow é um JSON. Antes de rodar, é validado contra o schema."*
Mostre o arquivo `examples\sdd-padrao.json` aberto no editor.

### 2. SC-1 — rodar 100% local, sem servidores (paridade com a POC)

```powershell
.venv\Scripts\sdd.exe run examples\sdd-padrao.json --story-id DEMO-1 --non-interactive
```

🎤 *"Mesmo resultado da POC, mas zero código Python de pipeline — só JSON + CLI."*
No fim aparece a **tabela de custo por step**. Mostre os artefatos gerados:

```powershell
$run = (Get-ChildItem output | Sort-Object LastWriteTime | Select-Object -Last 1).Name
Get-Content output\$run\spec.md
```

### 3. SC-3 — Governança (plataforma publica · TL habilita · dev só roda o catálogo)

```powershell
# plataforma publica a base
Invoke-RestMethod -Method Post -Uri "$env:SDD_REGISTRY_URL/workflows" -ContentType "application/json" -InFile examples\sdd-padrao.json

# dev tenta rodar SEM habilitar -> BLOQUEADO
.venv\Scripts\sdd.exe run sdd-padrao --story-id DEMO-2 --non-interactive
#   ^ erro: "não está no catálogo do time 'demo-squad'"

# TL habilita para o time
Invoke-RestMethod -Method Post -Uri "$env:SDD_REGISTRY_URL/teams/demo-squad/workflows/sdd-padrao/enable"

# agora o dev roda do catálogo
.venv\Scripts\sdd.exe run sdd-padrao --story-id DEMO-2 --non-interactive
```

🎤 *"O dev só roda o que o tech lead liberou. A governança vive no registry, não no cliente."*

### 4. SC-2 — Execução híbrida (split local + engine)

```powershell
.venv\Scripts\sdd.exe run examples\sdd-split-demo.json --story-id DEMO-3 --engine-url http://localhost:8002 --non-interactive
```

🎤 *"`context` rodou no harness local (chaves do dev); `spec` rodou no engine (chaves corporativas) — mesmo runtime, locais diferentes."*
Olhe o **Terminal 2 (engine)**: ele registra a execução do step `engine`.

### 5. ⭐ Clímax — Human-in-the-loop ao vivo

Rode o padrão **sem** `--non-interactive` para a plateia ver o gate de revisão:

```powershell
.venv\Scripts\sdd.exe run examples\sdd-padrao.json --story-id DEMO-4
```

Ele **pausa** no step `spec` e mostra:

```
[REVISÃO] 'spec' gerou: ...\output\<run_id>\spec.md
  [a] aprovar  [r] rejeitar+feedback  [q] cancelar
```

Demonstre um **`r`** com feedback (ex.: *"faça em português"*) → o step **regenera** com o feedback.
Depois **`a`** para seguir até o fim.

🎤 *"Gate humano nativo, com loop de rejeição e feedback — herdado da POC."*

---

## Encerramento

```powershell
# fecha os servidores: Ctrl+C nos Terminais 1 e 2
```

Os artefatos de cada run ficam em `output\<run_id>\` (ex.: `context.md`, `spec.md`, `plan.md`, `tasks.md`).

---

## Ordem narrativa sugerida (5–7 min)

1. **JSON + validação** (workflow como dado)
2. **Run local + tabela de custo** (paridade-POC sem hardcode)
3. **Governança** (bloqueia → libera)
4. **Split local/engine** (execução híbrida)
5. **HITL ao vivo** (clímax — gate humano com feedback)

---

## Notas para não tropeçar

- Rodou `pip install -e .`? Então o comando `sdd` existe e **não precisa de `PYTHONPATH`**. Sem o
  install editável, prefixe os comandos com `$env:PYTHONPATH="packages"` e use `python -m sdd_cli.main`.
- A `ANTHROPIC_API_KEY` precisa ser **válida**; o placeholder `sk-ant-...` do `.env_sample` dá `401`.
- Cada `run` cria uma pasta nova em `output\<run_id>\` — não há conflito entre runs da demo.
- Rode sempre a partir da **raiz do repo** (os caminhos `examples\...` e o schema são relativos a ela).
