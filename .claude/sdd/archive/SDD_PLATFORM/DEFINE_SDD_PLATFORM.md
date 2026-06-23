# DEFINE — Plataforma de Workflows SDD

> Fase 1 (Define) do workflow AgentSpec · derivado de `BRAINSTORM_SDD_PLATFORM.md`
> Data: 2026-06-23 · Status: ✅ **Shipped** (arquivado 2026-06-23) · **Clarity Score: 15/15**

---

## 1. Problema

A capacidade de SDD existe hoje como **POC** (`poc-agno/sdd-workflow.py`): um script único com o
pipeline (context → spec → plan → tasks) **hardcoded em Python**, config embutida no código
(modelo, gate HITL, hooks, skills, MCP, custo estimado à mão). Não é governável pelo time, não é
agnóstico de provider de forma estruturada, e a visão de custo é local e manual.

Para virar produto, o workflow precisa deixar de ser **código** e passar a ser **dado** — um
**JSON** interpretado por um runtime genérico sobre o **Agno** — consumível por devs no terminal,
governado por papéis (plataforma publica, tech lead seleciona) e com custo visível.

## 2. Personas

| Persona | Papel | Dor / Necessidade |
|---------|-------|-------------------|
| **Desenvolvedor** (consumidor) | Roda workflows de SDD no terminal/IDE via CLI | Rodar SDD sem pipeline hardcoded; só o que é aprovado; ver o custo do run |
| **Tech Lead** (curador) | **Seleciona/habilita** workflows publicados **e os customiza** (overrides + steps/inputs extras) dentro de limites; **não publica** base | Controlar o que o time roda, com quais modelos/limites, e adaptar sem autorar do zero |
| **Time de Plataforma** (autor) | **Autora e publica** as definições de workflow no registry | Ser dono do schema e das definições canônicas; versionar com segurança |

> **Papéis (resolvido):** o TL **seleciona um workflow habilitado E pode customizá-lo**
> (overrides de modelo/gate/limites + adicionar steps/inputs). A única coisa que o TL **não faz é
> publicar** — publicação/autoria base é do time de plataforma. A customização do TL é um
> **overlay governado** sobre uma base publicada, nunca uma publicação nova.

## 3. Objetivos

- O1: Tornar o workflow de SDD **definível por JSON** e executável por um runtime genérico sobre o Agno (eliminar o pipeline hardcoded).
- O2: Permitir que **devs rodem workflows do catálogo no terminal** via CLI, sem editar código.
- O3: Permitir **governança por papéis** — plataforma publica, TL seleciona/habilita e aplica overrides governados.
- O4: Ser **agnóstico de provider** via **aliases governados** (resolvendo capacidade do provider).
- O5: Dar **visão de custo** por run (tokens, USD, duração) cross-provider, com **limites de budget** de ação configurável.
- O6: Provar o modelo de **execução híbrida** (split local ↔ engine) com um **engine API simplificado**.

## 4. Critérios de sucesso (mensuráveis)

O MVP está "pronto" quando os **três** sinais abaixo funcionam juntos num único fluxo demonstrável:

- **SC-1 — Paridade-POC via JSON:** um dev roda, só com **JSON + CLI** (zero pipeline hardcoded),
  um workflow que produz artefatos equivalentes aos da POC (`output_demo/`).
- **SC-2 — Split de execução comprovado:** um workflow com **≥1 step `execution:"local"` e ≥1 step
  `execution:"engine"`** roda ponta-a-ponta; o runtime decide e despacha entre harness local e engine.
- **SC-3 — Governança ponta-a-ponta:** o time de plataforma **publica** um workflow no registry; o TL
  **seleciona/habilita** para o time; o dev **só consegue rodar o que está no catálogo**, com **custo reportado** ao final.

## 5. Requisitos funcionais

| ID | Prioridade | Requisito |
|----|-----------|-----------|
| FR-1 | Must | **Schema JSON do workflow** (campos do §5.1 do brainstorm: `requirements.capabilities`, `limits` em 3 níveis, `inputs`/`sensitive_inputs`, `steps[]` com `execution`, `gate`, `interaction`, `uses.{skills,mcps}`, `model.{name,extended_thinking,effort}`, `inputs`/`outputs`, `checks[]`) + **validação** do JSON contra o schema |
| FR-2 | Must | **Runtime JSON→Agno**: lê o JSON e monta o `Workflow` Agno dinamicamente, reproduzindo as capacidades da POC — HITL, skills, MCP, persistência/resume, prompt caching/compressão |
| FR-3 | Must | **CLI**: listar workflows do catálogo e disparar um run no terminal do dev (lê `inputs`/`sensitive_inputs`) |
| FR-4 | Must | **Registry service**: time de plataforma publica/versiona definições; TL seleciona/habilita p/ o time; expõe catálogo ao CLI; resolve **aliases** de provider |
| FR-5 | Must | **Gate HITL estruturado** (restaura a POC): `gate` com `on_reject=retry` + `max_retries` + **feedback do revisor reinjetado** no step. Fecha a lacuna #1 do rascunho (`gate:"hma"` binário) |
| FR-6 | Must | **Split de execução por step** (`execution: "local" | "engine"`); **engine API simplificado** executa steps `engine`; harness local executa steps `local` |
| FR-7 | Must | **Relatório de custo local** por run: tokens, USD estimado, duração por step e total — cross-provider (plataforma calcula o USD; Agno não precifica Claude) |
| FR-8 | Should | **Limites/budget** (`per_call`/`per_step`/`per_run`) com `on_exceed` configurável (`warning`/`pause-confirm`/`stop`); **default `warning` no MVP** |
| FR-9 | Must | **Aliases de provider governados** (`model.name` semântico → provider/modelo concreto), validando `requirements.capabilities` |
| FR-10 | Should | **`checks` declarativos** (`sensitive_content` → PII; `language` → checagem EN/PT) com `on_fail` (`pause`/`retry`) |
| FR-11 | Should | **Encadeamento por artefato nomeado** (`outputs:[...]` de um step alimenta `inputs:[...]` do próximo) |
| FR-12 | Must | **Customização governada do TL** (overlay): sobre um workflow **habilitado**, o TL pode sobrescrever `model`/alias, `gate` e `limits`, e **adicionar steps/inputs extras**, dentro dos limites definidos pela plataforma — **sem publicar** uma base nova. O overlay é versionado e escopado ao time |

## 6. Testes de aceitação (Given/When/Then)

- **AT-1 (SC-1, FR-1/2/3):** *Given* um workflow `sdd-padrao.json` válido no catálogo, *When* o dev roda `cli run sdd-padrao` com os inputs, *Then* o runtime executa os steps sobre o Agno e grava os artefatos esperados, sem nenhum código Python específico do workflow.
- **AT-2 (SC-2, FR-6):** *Given* um workflow com um step `execution:"local"` e um `execution:"engine"`, *When* o run é disparado, *Then* o step local executa no harness do dev e o step engine executa via engine API, e ambos completam encadeados.
- **AT-3 (SC-3, FR-4):** *Given* um workflow publicado pela plataforma e **não** habilitado pelo TL, *When* o dev tenta rodá-lo, *Then* o CLI o impede (não está no catálogo do time); *And* após o TL habilitar, o dev consegue rodar.
- **AT-8 (FR-12):** *Given* um workflow habilitado, *When* o TL aplica um overlay (override de `model` + um step extra) dentro dos limites, *Then* o dev passa a rodar a versão customizada; *And* um override que viole os limites da plataforma é rejeitado; *And* o TL não consegue publicar uma base nova.
- **AT-4 (FR-5):** *Given* um step com `gate` HITL, *When* o revisor rejeita com feedback, *Then* o step é re-executado com o feedback reinjetado, até `max_retries`.
- **AT-5 (FR-7):** *Given* um run concluído, *Then* o CLI exibe tokens, USD estimado e duração por step e total.
- **AT-6 (FR-9):** *Given* `model.name:"opus"` (alias) e `requirements.capabilities` incluindo `extended_thinking`, *When* o runtime resolve o alias, *Then* escolhe um provider/modelo concreto que satisfaz as capabilities; *And* falha de forma clara se nenhum satisfaz.
- **AT-7 (FR-10):** *Given* um step com `check sensitive_content on_fail:"pause"`, *When* o output contém PII, *Then* o run pausa para intervenção.

## 7. Restrições e requisitos não-funcionais

- NFR-1: **Agno** é o motor de execução (não reimplementar orquestração).
- NFR-2: **Terminal-first** — não depender de IDE específica.
- NFR-3: Providers no MVP: **Anthropic + OpenAI**; arquitetura aberta a mais (sem fallback no MVP).
- NFR-4: **Secret handling**: `sensitive_inputs` (ex.: `token`) tratados separadamente dos `inputs` comuns.
- NFR-5: **Identidade de chaves**: harness local usa chaves do dev; engine usa chaves corporativas — possivelmente no mesmo run.
- NFR-6: Custo USD calculado pela plataforma (tabela de preços por provider).

## 8. Fora de escopo (v2)

- Portal web (UI de governança) — registry no MVP é API/serviço, sem UI.
- **Fallback automático** entre providers.
- **Agregação central de custos** (dashboard por usuário/workflow/mês).
- **Enforcement de budget que aborta por padrão** — MVP usa `warning`; `stop`/`pause-confirm` ficam disponíveis no schema mas não são o default.
- **Publicação/autoria de workflow base pelo TL** — publicação é exclusiva da plataforma. (A **customização governada** pelo TL está **em escopo** — ver FR-12.)

## 9. Perguntas em aberto (para o /design)

1. **Modelo de dados do registry:** storage + auth; como representa a camada **base publicada (plataforma)** vs. **overlay habilitado/customizado (TL)** — ver FR-12; onde moram aliases e o catálogo de `checks`. Como o runtime mescla base + overlay e valida os limites do overlay.
2. ✅ ~~**Customização do TL**~~ → **resolvido**: TL seleciona habilitados **e customiza** (overrides + steps/inputs extras) como **overlay governado**; **não publica** base (FR-12, §8). Resta a mecânica de merge base↔overlay (ver Q1).
3. **Resolução de aliases:** mecânica alias→provider/modelo validando `capabilities`; onde a tabela vive.
4. **Enum de `execution`** e como o runtime despacha local vs. engine (e como passa artefatos entre eles).
5. **Cache/compressão:** default do runtime ou campo do schema (impacta custo).
6. **`gate:"hma"`:** definir o enum de gates e mapear para `on_reject`/`max_retries`/feedback.
7. **`prompt` por step:** obrigatório? como interage com `uses.skills` (ex.: step `spec` sem `prompt`).
8. **Workflow de teste do split:** definir o JSON com ≥1 step `engine` que comprova SC-2.

## 10. Clarity Score

| Elemento | Nota | Observação |
|----------|------|------------|
| Problema | 3 | POC hardcoded → plataforma governável/agnóstica/com custos |
| Usuários | 3 | 3 personas com papéis e dores explícitos |
| Objetivos | 3 | 6 objetivos rastreáveis (O1–O6) |
| Sucesso | 3 | SC-1/2/3 mensuráveis e demonstráveis juntos |
| Escopo | 3 | MVP vs v2 explícito; fronteira "customização do TL" resolvida (overlay governado, sem publicar — FR-12) |
| **Total** | **15/15** | ≥ 12 → aprovado para `/design` |

## 11. Próximo passo

```
/design .claude/sdd/features/DEFINE_SDD_PLATFORM.md
```
