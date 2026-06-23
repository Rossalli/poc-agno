"""
SDD Workflow: context → spec-business → spec-tech → plan → tasks

Pipeline de SDD usando Agno.
Cada step tem um agente Claude especializado e escreve um artefato Markdown em ./output/.
Os steps de spec e plan pausam para revisão humana (HITL) via CLI interativo:
o revisor aprova (avança), rejeita com feedback (regenera) ou cancela o workflow.

Uso:
    python sdd-workflow.py URL_OU_TEXTO_HISTORIA URL_OU_TEXTO_CONSTITUICAO
    python sdd-workflow.py  # modo interativo — solicita cada input via stdin
"""

import asyncio
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
# override=True: o .env tem prioridade sobre variáveis já presentes no ambiente
# do sistema/shell.
load_dotenv(override=True)

from agno.agent import Agent
from agno.guardrails import PIIDetectionGuardrail
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIChat
from agno.skills import Skills
from agno.skills.loaders import LocalSkills
from agno.tools.github import GithubTools
from agno.run.base import RunStatus
from agno.db.sqlite import SqliteDb
from agno.workflow import OnError, OnReject, OnTimeout, Step, StepInput, StepOutput, Workflow

OUTPUT_DIR = Path("output")
# Garante a pasta no import: o SqliteDb (instanciado na definição do Workflow) aponta
# para output/sdd_state.db, e o SQLite falha se o diretório não existir. Assim
# pode apagar a pasta output/ inteira entre testes sem quebrar o próximo run.
OUTPUT_DIR.mkdir(exist_ok=True)

# Acumulado pelos post hooks durante o run; usado por _print_metrics no final.
_run_metrics: list[dict] = []

# Preços Anthropic em $/M tokens (input, output, cache_write, cache_read).
# Agno não calcula custo automaticamente para Claude, então fazemos aqui.
_ANTHROPIC_PRICING: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-4":   (15.00, 75.00, 18.75, 1.50),
    "claude-sonnet-4": ( 3.00, 15.00,  3.75, 0.30),
    "claude-haiku-4":  ( 0.80,  4.00,  1.00, 0.08),
}


def _estimate_cost(model_id: str, m) -> float | None:
    """Estima custo em USD com base no ID do modelo e contagem de tokens."""
    for prefix, (p_in, p_out, p_cw, p_cr) in _ANTHROPIC_PRICING.items():
        if prefix in model_id:
            return (
                (m.input_tokens or 0) * p_in
                + (m.output_tokens or 0) * p_out
                + (m.cache_write_tokens or 0) * p_cw
                + (m.cache_read_tokens or 0) * p_cr
            ) / 1_000_000
    return None

# Regex que detecta os padrões de PII mais comuns para mascarar no output gerado.
# Aplicado depois que o LLM responde, como segunda camada de proteção além do guardrail de input.
_PII = re.compile(
    r"\b("
    r"|\d{4}[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}"           # cartão de crédito
    r"|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"    # e-mail
    r"|\d{3}[\s.\-]?\d{3}[\s.\-]?\d{4}"                      # telefone
    r")\b"
)


def _mask_pii(text: str) -> str:
    """Substitui ocorrências de PII por asteriscos de mesmo tamanho."""
    return _PII.sub(lambda m: "*" * len(m.group(0)), text)


# Heading H1 Markdown no início de uma linha — marca onde o artefato "real" começa.
_H1 = re.compile(r"^# .+", re.MULTILINE)


def _strip_preamble(text: str) -> str:
    """Remove o chain-of-thought que alguns agentes emitem antes do artefato.

    Agentes que usam tools/skills costumam prefixar o output com prosa do tipo
    "I'll fetch..." / "I'll start by loading...". O conteúdo real começa no
    primeiro heading H1 (`# Título`). Cortamos tudo antes dele. Se não houver H1,
    devolvemos o texto intacto (não destruímos conteúdo inesperado).
    """
    m = _H1.search(text)
    return text[m.start():] if m else text


# Mapeia o nome do step (Step.name) ao artefato que ele escreve, para o laço de
# revisão saber qual arquivo apresentar ao revisor.
_STEP_ARTIFACT = {
    "spec-business": "spec-b.md",
    "spec-tech": "spec-t.md",
    "plan": "plan.md",
}


def _prompt_reviewer(step_name: str) -> str | None:
    """Pede a decisão do revisor via stdin para um step pausado.

    Retorna None se aprovado, ou a string de feedback se rejeitado.
    Lança RuntimeError se o usuário cancelar (escolha 'q' / EOF / Ctrl+C).
    """
    artifact = _STEP_ARTIFACT.get(step_name)
    if artifact:
        print(f"\n[REVISAO] '{step_name}' gerou: {(OUTPUT_DIR / artifact).resolve()}")
    else:
        print(f"\n[REVISAO] '{step_name}' aguardando confirmacao")
    print("  Abra o arquivo, revise e escolha:")
    print("  [a] Aprovar e continuar")
    print("  [r] Rejeitar e fornecer feedback (regenera)")
    print("  [q] Cancelar o workflow")
    while True:
        try:
            choice = input("\n  Sua escolha [a/r/q]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            raise RuntimeError(f"[{step_name}] Workflow cancelado pelo usuario")
        if choice == "a":
            return None
        if choice == "r":
            try:
                feedback = input("  Feedback (descreva o que está errado): ").strip()
            except (EOFError, KeyboardInterrupt):
                raise RuntimeError(f"[{step_name}] Workflow cancelado pelo usuario")
            if not feedback:
                print("  Feedback vazio — tente novamente.")
                continue
            return feedback
        if choice == "q":
            raise RuntimeError(f"[{step_name}] Workflow cancelado pelo usuario")
        print("  Opcao invalida. Use 'a', 'r' ou 'q'.")


def _write(filename: str, content: str) -> None:
    """Persiste o artefato gerado em output/<filename>."""
    OUTPUT_DIR.mkdir(exist_ok=True)
    (OUTPUT_DIR / filename).write_text(content, encoding="utf-8")


def _log(step: str, msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{step}] {msg}", flush=True)


# -----------------------------------------------------------------------------
# MODELOS E LIMITES
#
# Todos os agentes usam Claude (Anthropic). Parâmetros configuráveis:
#   max_tokens  → limita o output gerado por chamada
#   temperature → 0 = determinístico, 1 = criativo; 0.2 equilibra consistência e variação
#   timeout     → segundos antes de timeout HTTP ao provider
#
# CompressionManager → comprime tool results acumulados quando o contexto
#                      ultrapassar compress_token_limit tokens. Usa gpt-4o-mini
#                      (via OpenAI) por ser mais barato para compressão.
#                      Requer OPENAI_API_KEY apenas para esta função.
# -----------------------------------------------------------------------------
from agno.compression import CompressionManager

_compression = CompressionManager(
    model=OpenAIChat(id="gpt-4o-mini"),  # modelo barato usado exclusivamente para compressão
    compress_token_limit=80_000,         # dispara ao acumular 80k tokens de contexto
)

def _claude_model(model_id: str, **kwargs) -> Claude:
    """Instancia um modelo Claude (Anthropic) com prompt caching ligado.

    cache_system_prompt=True liga o prompt caching da Anthropic para o system
    prompt construído pelo agente. Para cachear também o conteúdo grande e estável
    (context, spec-b), os executors o injetam via system_prompt_blocks — ver abaixo.
    """
    kwargs.setdefault("cache_system_prompt", True)
    return Claude(id=model_id, **kwargs)


# -----------------------------------------------------------------------------
# CACHE DE CONTEÚDO ESTÁVEL (system_prompt_blocks)
#
# O CompressionManager só comprime tool results, não o prompt do usuário; e o
# cache_system_prompt sozinho não cobre o conteúdo grande (context/spec-b), porque
# ele ia no prompt do USUÁRIO. Aqui movemos esse conteúdo para um bloco de SYSTEM
# marcado com cache=True (prompt caching da Anthropic).
#
# Ganho real: a 1ª chamada ESCREVE o cache (~1,25× o input daquele trecho); as
# leituras seguintes do MESMO conteúdo dentro da janela de ~5 min custam ~0,1×.
# Ou seja, o desconto aparece em RE-EXECUÇÕES de HITL (rejeição → regenera com o
# mesmo context) e em re-runs próximos — não num primeiro passe sem rejeição.
#
# _SYS_BLOCKS guarda o texto por agente; o executor o preenche antes de agent.run()
# e o callable (avaliado a cada request) devolve o bloco cacheável atualizado.
# -----------------------------------------------------------------------------
from agno.models.anthropic.claude import SystemPromptBlock

_SYS_BLOCKS: dict[str, str] = {}


def _cached_block_factory(agent_name: str):
    """Retorna um callable que entrega o conteúdo estável de `agent_name` como
    bloco de system cacheável (ou nenhum bloco, se ainda não preenchido)."""
    def _factory() -> list[SystemPromptBlock]:
        text = _SYS_BLOCKS.get(agent_name, "")
        return [SystemPromptBlock(text=text, cache=True)] if text.strip() else []
    return _factory


_claude = _claude_model(
    "claude-sonnet-4-6",
    max_tokens=4096,
    temperature=0.2,
    timeout=120.0,
)


# -----------------------------------------------------------------------------
# SKILLS
#
# Skills são pastas com um SKILL.md que expõe instruções e referências ao agente.
# O agente recebe automaticamente três ferramentas:
#   get_skill_instructions(name)           → carrega o body do SKILL.md
#   get_skill_reference(name, path)        → carrega um arquivo de references/
#   get_skill_script(name, path, execute)  → lê/executa um script de scripts/
#
# O agente descobre as skills disponíveis no system prompt e as consulta sob demanda.
# Aqui: spec-quality guia os agentes a carregar o checklist correto antes de gerar.
# -----------------------------------------------------------------------------
_spec_skills = Skills(loaders=[LocalSkills("skills/")])


# -----------------------------------------------------------------------------
# POST HOOKS
#
# post_hooks são funções chamadas após cada run do agente.
# O Agno injeta automaticamente os parâmetros que a função declarar — não é
# necessário aceitar todos. Parâmetros disponíveis:
#   run_output  → RunOutput com .content, .metrics (tokens, custo, duração)
#   agent       → a instância do Agent que executou
#   session     → AgentSession com histórico
#   run_context → RunContext com metadados do run
#   user_id     → id do usuário (se configurado)
# -----------------------------------------------------------------------------
def _log_run(run_output, agent) -> None:
    """Registra um resumo de cada run em output/run-log.md e em _run_metrics.

    Útil para auditoria: mostra qual agente rodou, quando, quantos tokens
    consumiu, quanto custou e um preview do output gerado.
    """
    log_path = OUTPUT_DIR / "run-log.md"
    OUTPUT_DIR.mkdir(exist_ok=True)

    m = run_output.metrics
    model_id = getattr(getattr(agent, "model", None), "id", "") or ""

    # duration: stop_timer() é chamado depois dos post hooks, então m.duration ainda é None.
    # Lemos o timer em andamento como fallback.
    dur_val: float | None = None
    if m:
        if m.duration is not None:
            dur_val = m.duration
        elif m.timer is not None:
            dur_val = m.timer.elapsed

    # cost: Agno não calcula custo para Claude — estimamos com tabela de preços.
    cost_val: float | None = (m.cost if m and m.cost is not None else None)
    if cost_val is None and m:
        cost_val = _estimate_cost(model_id, m)

    tokens = f"{m.total_tokens} tokens (↑{m.input_tokens} ↓{m.output_tokens})" if m else "—"
    duration = f"{dur_val:.1f}s" if dur_val is not None else "—"
    cost = f"${cost_val:.5f}" if cost_val is not None else "—"
    preview = str(run_output.content or "")[:200].replace("\n", " ")

    entry = (
        f"\n### {agent.name} — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- **Tokens:** {tokens}\n"
        f"- **Duração:** {duration}  **Custo (est.):** {cost}\n"
        f"- **Preview:** {preview}…\n"
    )

    with open(log_path, "a", encoding="utf-8") as f:
        f.write(entry)

    # Agno só agrega métricas de executor_type "agent"/"team", não de funções customizadas.
    # Coletamos aqui para exibir a tabela correta no final do run.
    _run_metrics.append({
        "agent": agent.name,
        "in": m.input_tokens or 0 if m else 0,
        "out": m.output_tokens or 0 if m else 0,
        "total": m.total_tokens or 0 if m else 0,
        "cache": m.cache_read_tokens or 0 if m else 0,
        "dur": dur_val or 0.0,
        "cost": cost_val,
    })


def _check_required_sections(run_output, agent) -> None:
    """Verifica se o output contém as seções obrigatórias do artefato esperado.

    Lança um aviso no log se alguma seção crítica estiver ausente.
    Não bloqueia o workflow — serve como alerta para o revisor humano.

    Os agentes podem escrever em inglês ou pt-BR, então cada seção é um conjunto
    de sinônimos aceitáveis (EN + PT): a seção é considerada presente se QUALQUER
    sinônimo aparecer no conteúdo. Isso evita os falsos-positivos de quando o doc
    sai em português mas a checagem buscava só o termo em inglês.
    """
    # Cada item é uma lista de sinônimos; basta um casar para a seção contar como presente.
    required: dict[str, list[list[str]]] = {
        "spec-business-agent": [
            ["Objectives", "Objetivos"],
            ["User Roles", "Papéis", "Perfis", "Usuários"],
            ["Functional Requirements", "Requisitos Funcionais"],
            ["Acceptance Criteria", "Critérios de Aceitação", "Critérios de Aceite"],
            ["Edge Cases", "Casos de Borda", "Casos Limite", "Casos Extremos"],
            ["Out-of-Scope", "Out of Scope", "Fora de Escopo", "Fora do Escopo"],
        ],
        "spec-tech-agent": [
            ["Architecture", "Arquitetura"],
            ["Data Model", "Modelo de Dados", "Modelos de Dados"],
            ["API"],
            ["Tech Stack", "Stack", "Tecnologias"],
            ["Non-Functional", "Não Funcionais", "Nao Funcionais"],
            ["Security", "Segurança", "Seguranca"],
        ],
        "plan-agent": [
            ["Milestone", "Marco", "Etapa"],
            ["Definition of Done", "Definição de Pronto", "Critério de Conclusão", "Test"],
        ],
        "task-agent": [["- [ ]"]],
    }
    sections = required.get(agent.name, [])
    if not sections:
        return

    content = str(run_output.content or "").lower()
    missing = [
        synonyms[0]  # rotula pelo termo canônico (1º sinônimo)
        for synonyms in sections
        if not any(term.lower() in content for term in synonyms)
    ]
    if missing:
        log_path = OUTPUT_DIR / "run-log.md"
        OUTPUT_DIR.mkdir(exist_ok=True)
        warn = f"\n> ⚠️ **{agent.name}** — seções possivelmente ausentes: {', '.join(missing)}\n"
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(warn)


# -----------------------------------------------------------------------------
# STEP 1 — CONTEXT
#
# Recebe dois inputs separados: história e constituição.
# Cada um pode ser uma URL do GitHub ou texto direto.
# Quando é uma URL, o agente usa GithubTools.get_file_content para buscar
# o conteúdo antes de processar.
#
# O input chega como dict: {"historia": "...", "constituicao": "..."}
# passado via workflow.run(input={"historia": ..., "constituicao": ...}).
#
# Validação automática (sem revisão humana):
#   - PIIDetectionGuardrail mascara dados sensíveis no INPUT antes de enviar ao LLM
#   - _mask_pii() varre o OUTPUT gerado e mascara qualquer PII remanescente
#
# Saída: output/context.md
# -----------------------------------------------------------------------------
# GithubTools autentica na inicialização — só incluir se o token estiver disponível.
# Sem o token, o agente ainda funciona com inputs de texto direto.
_github_tools = [GithubTools()] if os.environ.get("GITHUB_ACCESS_TOKEN") else []

# -----------------------------------------------------------------------------
# GITHUB VIA MCP (opcional)
#
# Se configurado por env, o step context lê os arquivos de história/constituição
# por um servidor MCP do GitHub em vez do GithubTools nativo. MCPTools é um context
# manager ASSÍNCRONO, por isso o context_executor é async e usa agent.arun().
#
#   GITHUB_MCP_URL     → servidor remoto (transport streamable-http); o token vai
#                        no header Authorization: Bearer
#   GITHUB_MCP_COMMAND → servidor local via stdio
#                        (ex.: "npx -y @modelcontextprotocol/server-github");
#                        o token é repassado via env GITHUB_PERSONAL_ACCESS_TOKEN
#
# Sem nenhuma das duas, _make_github_mcp() retorna None e o context usa GithubTools.
# -----------------------------------------------------------------------------
from agno.tools.mcp import MCPTools

_github_mcp_url = os.environ.get("GITHUB_MCP_URL", "")
_github_mcp_command = os.environ.get("GITHUB_MCP_COMMAND", "")


def _make_github_mcp() -> "MCPTools | None":
    """Cria o MCPTools do GitHub se configurado por env; senão None (usa GithubTools)."""
    token = os.environ.get("GITHUB_ACCESS_TOKEN", "")
    if _github_mcp_url:
        from agno.tools.mcp.params import StreamableHTTPClientParams
        headers = {"Authorization": f"Bearer {token}"} if token else None
        return MCPTools(
            transport="streamable-http",
            server_params=StreamableHTTPClientParams(url=_github_mcp_url, headers=headers),
        )
    if _github_mcp_command:
        env = {"GITHUB_PERSONAL_ACCESS_TOKEN": token} if token else None
        return MCPTools(command=_github_mcp_command, env=env)
    return None


# Tools do context: se o MCP do GitHub estiver configurado, passamos o MCPTools
# direto na lista de tools do agente — o Agno conecta (connect_mcp_tools) antes do
# arun() e desconecta depois, automaticamente. Sem MCP, usa o GithubTools nativo.
_github_mcp = _make_github_mcp()
_context_tools = [_github_mcp] if _github_mcp is not None else _github_tools

_context_agent = Agent(
    name="context-agent",
    model=_claude,
    tools=_context_tools,
    compression_manager=_compression,
    instructions=(
        "You receive a JSON object with two keys: 'historia' and 'constituicao'. "
        "Each value is either a GitHub URL or the raw text content. "
        "For any value that is a GitHub URL (github.com/owner/repo/blob/branch/path), "
        "use the available GitHub tools to fetch the file's content before proceeding, "
        "parsing owner, repo, branch (ref) and file path from the URL. "
        "Then synthesize both documents into a single structured context document in Markdown. "
        "Sections: Problem Statement, Project Purpose, Success Metrics, Target Users, "
        "Key Constraints, Compliance & Regulatory Context, Out of Scope, "
        "Existing System Landscape, Domain Concepts (Ubiquitous Language), "
        "Stakeholders & Decision Authority, Assumptions & Dependencies, Source References."
        "Do NOT include personal names, email addresses, phone numbers, or any "
        "personally identifiable information in the output."
    ),
    pre_hooks=[PIIDetectionGuardrail(mask_pii=True)],
    post_hooks=[_log_run],
)


async def context_executor(si: StepInput) -> StepOutput:
    _log("context", "iniciando — buscando historia e constituicao...")
    if isinstance(si.input, dict):
        historia = si.input.get("historia", "")
        constituicao = si.input.get("constituicao", "")
        prompt = f"historia: {historia}\nconstituicao: {constituicao}"
    else:
        prompt = (si.input or "").strip()

    # arun() é async porque, se houver MCPTools nas tools, o Agno o conecta antes e
    # desconecta depois automaticamente (gestão nativa do ciclo de vida do MCP).
    # Sem MCP, arun roda normalmente com o GithubTools.
    via = "MCP" if _github_mcp is not None else "GithubTools"
    _log("context", f"chamando Claude via {via} (pode levar alguns segundos)...")
    try:
        result = await _context_agent.arun(prompt)
    except Exception as e:
        _log("context", f"ERRO ao chamar o agente: {e}")
        raise RuntimeError(f"[context] falha no agente: {e}") from e

    if result.status == RunStatus.error:
        _log("context", f"ERRO retornado pelo agente: {result.content}")
        raise RuntimeError(f"[context] agente retornou erro — abortando")

    content = _strip_preamble(_mask_pii(str(result.content or "")))
    if not content.strip():
        _log("context", "ERRO: agente retornou conteudo vazio")
        raise RuntimeError("[context] agente retornou conteudo vazio — abortando")

    _write("context.md", content)
    _log("context", f"concluido -> output/context.md ({len(content)} chars)")
    return StepOutput(content=content)


# -----------------------------------------------------------------------------
# STEP 2 — SPEC BUSINESS
#
# Recebe o context.md e produz a especificação de negócio.
# O agente valida internamente se edge cases estão cobertos e se a spec
# está alinhada com o contexto fornecido.
#
# Revisão humana (HITL nativo): o step é marcado com requires_output_review=True;
# o Agno pausa após o executor retornar, com o artefato disponível para revisão.
# O laço no __main__ lê a decisão e chama confirm()/reject(). Em rejeição
# (on_reject=retry), o feedback volta ao executor via
# si.additional_data["rejection_feedback"], até hitl_max_retries tentativas.
#
# Saída: output/spec-b.md
# -----------------------------------------------------------------------------
_spec_b_agent = Agent(
    name="spec-business-agent",
    model=_claude_model("claude-opus-4-8", system_prompt_blocks=_cached_block_factory("spec-business-agent")),
    compression_manager=_compression,
    skills=_spec_skills,
    instructions=(
        "You are a business analyst. "
        "Before writing, call get_skill_reference('spec-quality', 'business-checklist.md') "
        "to load the required sections and quality gates. "
        "Given a context document, write a complete business specification in Markdown. "
        "Sections: Objectives, User Roles, Functional Requirements, Acceptance Criteria, "
        "Edge Cases, Out-of-Scope Items. "
        "Validate that: (1) all edge cases are covered, (2) the spec is fully consistent "
        "with the provided context."
    ),
    post_hooks=[_log_run, _check_required_sections],
)


def spec_business_executor(si: StepInput) -> StepOutput:
    context = si.get_step_content("context") or ""
    # Em uma re-execução por rejeição, o Agno injeta o feedback do revisor aqui.
    feedback = (si.additional_data or {}).get("rejection_feedback", "") if si.additional_data else ""
    _log("spec-business", f"iniciando{'  [com feedback do revisor]' if feedback else ''}...")
    # Conteúdo estável (context) vai num bloco de system cacheável; só a parte
    # variável (instrução + feedback) fica no prompt do usuário. Em re-execuções
    # de HITL, o context é lido do cache em vez de reenviado a preço cheio.
    _SYS_BLOCKS["spec-business-agent"] = f"# Context\n\n{context}"
    prompt = "Write the complete business specification now."
    if feedback:
        prompt += f"\n\n# Reviewer Feedback (apply to this revision)\n\n{feedback}"
    _log("spec-business", "chamando Claude Opus (pode levar 20-60s)...")
    try:
        result = _spec_b_agent.run(prompt)
    except Exception as e:
        _log("spec-business", f"ERRO ao chamar o agente: {e}")
        raise RuntimeError(f"[spec-business] falha no agente: {e}") from e

    if result.status == RunStatus.error:
        _log("spec-business", f"ERRO retornado pelo agente: {result.content}")
        raise RuntimeError("[spec-business] agente retornou erro — abortando")

    content = _strip_preamble(str(result.content or ""))
    if not content.strip():
        _log("spec-business", "ERRO: agente retornou conteudo vazio")
        raise RuntimeError("[spec-business] agente retornou conteudo vazio — abortando")

    _write("spec-b.md", content)
    _log("spec-business", f"artefato gerado -> output/spec-b.md ({len(content)} chars) — aguardando revisao")
    return StepOutput(content=content)


# -----------------------------------------------------------------------------
# STEP 3 — SPEC TECH
#
# Recebe context.md + spec-b.md e produz a especificação técnica.
# O agente valida se cada requisito de negócio tem um caminho de implementação
# tecnicamente viável e se a spec é consistente com os documentos anteriores.
#
# Revisão humana (HITL via CLI): igual ao step anterior — pausa, aprova ou rejeita com feedback.
#
# Saída: output/spec-t.md
# -----------------------------------------------------------------------------
_spec_t_agent = Agent(
    name="spec-tech-agent",
    model=_claude_model("claude-opus-4-8", system_prompt_blocks=_cached_block_factory("spec-tech-agent")),
    compression_manager=_compression,
    skills=_spec_skills,
    instructions=(
        "You are a senior software architect. "
        "Before writing, call get_skill_reference('spec-quality', 'tech-checklist.md') "
        "to load the required sections and quality gates. "
        "Given a context document and a business specification, write a technical "
        "specification in Markdown. "
        "Sections: Architecture Overview, Data Models, API Contracts, Tech Stack, "
        "Non-Functional Requirements, Security Considerations. "
        "Validate that: (1) every business requirement has a technically viable "
        "implementation path, (2) the spec is consistent with context and business spec."
    ),
    post_hooks=[_log_run, _check_required_sections],
)


def spec_tech_executor(si: StepInput) -> StepOutput:
    context = si.get_step_content("context") or ""
    spec_b = si.get_step_content("spec-business") or ""
    feedback = (si.additional_data or {}).get("rejection_feedback", "") if si.additional_data else ""
    _log("spec-tech", f"iniciando{'  [com feedback do revisor]' if feedback else ''}...")
    # Conteúdo estável (context + business spec) vai num bloco de system cacheável;
    # só a instrução + feedback ficam no prompt do usuário.
    _SYS_BLOCKS["spec-tech-agent"] = f"# Context\n\n{context}\n\n# Business Spec\n\n{spec_b}"
    prompt = "Write the complete technical specification now."
    if feedback:
        prompt += f"\n\n# Reviewer Feedback (apply to this revision)\n\n{feedback}"
    _log("spec-tech", "chamando Claude Opus (pode levar 20-60s)...")
    try:
        result = _spec_t_agent.run(prompt)
    except Exception as e:
        _log("spec-tech", f"ERRO ao chamar o agente: {e}")
        raise RuntimeError(f"[spec-tech] falha no agente: {e}") from e

    if result.status == RunStatus.error:
        _log("spec-tech", f"ERRO retornado pelo agente: {result.content}")
        raise RuntimeError("[spec-tech] agente retornou erro — abortando")

    content = _strip_preamble(str(result.content or ""))
    if not content.strip():
        _log("spec-tech", "ERRO: agente retornou conteudo vazio")
        raise RuntimeError("[spec-tech] agente retornou conteudo vazio — abortando")

    _write("spec-t.md", content)
    _log("spec-tech", f"artefato gerado -> output/spec-t.md ({len(content)} chars) — aguardando revisao")
    return StepOutput(content=content)


# -----------------------------------------------------------------------------
# STEP 4 — PLAN
#
# Recebe spec-t.md e produz o plano de implementação estruturado em milestones.
# O agente valida se todas as tarefas têm critério de teste definido e sinaliza
# tarefas com risco ou dependências externas.
#
# Revisão humana (HITL via CLI): igual aos steps anteriores — pausa, aprova ou rejeita com feedback.
#
# Saída: output/plan.md
# -----------------------------------------------------------------------------
_plan_agent = Agent(
    name="plan-agent",
    model=_claude_model("claude-sonnet-4-6", max_tokens=4096, temperature=0.2, timeout=120.0),
    instructions=(
        "You are a software engineering lead. "
        "Given a technical specification, write a detailed implementation plan in Markdown. "
        "Structure as numbered milestones, each with tasks. "
        "Every task must be testable: include a definition of done and test criteria. "
        "Flag tasks that carry risk or have dependencies on other tasks."
    ),
    post_hooks=[_log_run, _check_required_sections],
)


def plan_executor(si: StepInput) -> StepOutput:
    spec_t = si.get_step_content("spec-tech") or ""
    feedback = (si.additional_data or {}).get("rejection_feedback", "") if si.additional_data else ""
    _log("plan", f"iniciando{'  [com feedback do revisor]' if feedback else ''}...")
    prompt = f"# Technical Spec\n\n{spec_t}"
    if feedback:
        prompt += f"\n\n# Reviewer Feedback (apply to this revision)\n\n{feedback}"
    _log("plan", "chamando Claude Sonnet...")
    try:
        result = _plan_agent.run(prompt)
    except Exception as e:
        _log("plan", f"ERRO ao chamar o agente: {e}")
        raise RuntimeError(f"[plan] falha no agente: {e}") from e

    if result.status == RunStatus.error:
        _log("plan", f"ERRO retornado pelo agente: {result.content}")
        raise RuntimeError("[plan] agente retornou erro — abortando")

    content = _strip_preamble(str(result.content or ""))
    if not content.strip():
        _log("plan", "ERRO: agente retornou conteudo vazio")
        raise RuntimeError("[plan] agente retornou conteudo vazio — abortando")

    _write("plan.md", content)
    _log("plan", f"artefato gerado -> output/plan.md ({len(content)} chars) — aguardando revisao")
    return StepOutput(content=content)


# -----------------------------------------------------------------------------
# STEP 5 — TASKS
#
# Recebe plan.md e quebra o plano em tasks atômicas e acionáveis.
# Cada task é formatada como item de checklist Markdown, agrupada por milestone.
# Sem revisão humana — é a etapa final de execução mecânica do pipeline.
#
# Saída: output/tasks.md
# -----------------------------------------------------------------------------
_task_agent = Agent(
    name="task-agent",
    model=_claude_model("claude-sonnet-4-6", max_tokens=4096, temperature=0.2, timeout=120.0),
    instructions=(
        "You are a Scrum master and project manager. "
        "Given an implementation plan, break it into atomic, actionable tasks. "
        "Format as a Markdown checklist (`- [ ] Task description`). "
        "Each task should be completable in 1-4 hours. "
        "Group tasks under their milestone/epic headings."
    ),
    post_hooks=[_log_run, _check_required_sections],
)


def tasks_executor(si: StepInput) -> StepOutput:
    _log("tasks", "iniciando breakdown do plano em tasks atomicas...")
    plan = si.get_step_content("plan") or ""
    _log("tasks", "chamando Claude Sonnet...")
    try:
        result = _task_agent.run(f"# Plan\n\n{plan}")
    except Exception as e:
        _log("tasks", f"ERRO ao chamar o agente: {e}")
        raise RuntimeError(f"[tasks] falha no agente: {e}") from e

    if result.status == RunStatus.error:
        _log("tasks", f"ERRO retornado pelo agente: {result.content}")
        raise RuntimeError("[tasks] agente retornou erro — abortando")

    content = _strip_preamble(str(result.content or ""))
    if not content.strip():
        _log("tasks", "ERRO: agente retornou conteudo vazio")
        raise RuntimeError("[tasks] agente retornou conteudo vazio — abortando")

    _write("tasks.md", content)
    _log("tasks", f"concluido -> output/tasks.md ({len(content)} chars)")
    return StepOutput(content=content)


# -----------------------------------------------------------------------------
# WORKFLOW
#
# Workflow recebe steps como lista plana (não wrapped em Steps()).
# Os steps 2, 3 e 4 usam o HITL nativo do Agno (requires_output_review): o workflow
# pausa após gerar o artefato e o laço no __main__ resolve a revisão via
# continue_run(). Esse fluxo roda em CLI/código puro — não exige o Playground.
# -----------------------------------------------------------------------------
# HITL nativo: steps de spec/plan usam requires_output_review — o step EXECUTA,
# produz o artefato e SÓ ENTÃO o workflow pausa, com o output disponível para o
# revisor (post-execution review). (requires_confirmation, por contraste, pausa
# ANTES de executar — não serve aqui, pois o revisor precisa ver o artefato.)
# O laço pause/resume no __main__ lê a decisão do revisor e chama confirm()/reject().
#   on_reject=OnReject.retry  → rejeitar re-executa o step; o feedback chega ao
#                               executor via si.additional_data["rejection_feedback"]
#   hitl_max_retries=3        → limite de regenerações antes de cancelar
# db=SqliteDb persiste o run pausado: pode-se retomar por run_id após falha/crash,
# sem re-executar os steps já aprovados.
_HITL = dict(requires_output_review=True, on_reject=OnReject.retry, hitl_max_retries=3)

sdd_workflow = Workflow(
    name="SDD Workflow",
    db=SqliteDb(db_file=str(OUTPUT_DIR / "sdd_state.db")),
    steps=[
        Step(
            name="context",
            executor=context_executor,
            description="Busca a história no GitHub (ou recebe texto) e sintetiza context.md",
            max_retries=0,
            on_error=OnError.fail,
        ),
        Step(
            name="spec-business",
            executor=spec_business_executor,
            description="Gera a especificação de negócio a partir do contexto → spec-b.md",
            max_retries=0,
            on_error=OnError.fail,
            **_HITL,
        ),
        Step(
            name="spec-tech",
            executor=spec_tech_executor,
            description="Gera a especificação técnica a partir do contexto + spec de negócio → spec-t.md",
            max_retries=0,
            on_error=OnError.fail,
            **_HITL,
        ),
        Step(
            name="plan",
            executor=plan_executor,
            description="Gera o plano de implementação a partir da spec técnica → plan.md",
            max_retries=0,
            on_error=OnError.fail,
            **_HITL,
        ),
        Step(
            name="tasks",
            executor=tasks_executor,
            description="Quebra o plano em tasks atômicas com checklist Markdown → tasks.md",
            max_retries=0,
            on_error=OnError.fail,
        ),
    ],
)


# -----------------------------------------------------------------------------
# MÉTRICAS
#
# O Agno popula result.metrics (WorkflowMetrics) automaticamente após cada run.
# WorkflowMetrics contém:
#   - duration              → tempo total de execução do workflow (segundos)
#   - steps[name].metrics   → RunMetrics por step:
#       input_tokens / output_tokens / total_tokens
#       duration            → tempo do step (segundos)
#       cost                → custo estimado em USD (quando disponível)
#       cache_read_tokens   → tokens lidos do cache (Anthropic prompt caching)
#       cache_write_tokens  → tokens gravados no cache
# -----------------------------------------------------------------------------
def _print_metrics(_result=None) -> None:
    # Agno não agrega métricas de executors customizados (executor_type != "agent"/"team"),
    # por isso usamos _run_metrics coletado pelos post hooks durante o run.
    if not _run_metrics:
        print("\nNenhuma métrica disponível.")
        return

    col = {"agent": 24, "in": 10, "out": 10, "total": 10, "cache": 9, "dur": 9, "cost": 10}
    header = (
        f"{'Agente':<{col['agent']}}"
        f"{'In tokens':>{col['in']}}"
        f"{'Out tokens':>{col['out']}}"
        f"{'Total':>{col['total']}}"
        f"{'Cache R':>{col['cache']}}"
        f"{'Dur (s)':>{col['dur']}}"
        f"{'Custo USD':>{col['cost']}}"
    )
    sep = "-" * len(header)

    print(f"\n{sep}")
    print("METRICAS POR AGENTE")
    print(sep)
    print(header)
    print(sep)

    totals = {"in": 0, "out": 0, "total": 0, "cache": 0, "dur": 0.0, "cost": 0.0}

    for row in _run_metrics:
        in_t = row["in"]
        out_t = row["out"]
        tot = row["total"]
        cr = row["cache"]
        dur = row["dur"]
        cost = row["cost"] or 0.0

        totals["in"] += in_t
        totals["out"] += out_t
        totals["total"] += tot
        totals["cache"] += cr
        totals["dur"] += dur
        totals["cost"] += cost

        cost_str = f"${cost:.4f}" if row["cost"] is not None else "—"
        print(
            f"{row['agent']:<{col['agent']}}"
            f"{in_t:>{col['in']}}"
            f"{out_t:>{col['out']}}"
            f"{tot:>{col['total']}}"
            f"{cr:>{col['cache']}}"
            f"{dur:>{col['dur']}.1f}"
            f"{cost_str:>{col['cost']}}"
        )

    print(sep)
    cost_tot = f"${totals['cost']:.4f}" if totals["cost"] else "—"
    print(
        f"{'TOTAL':<{col['agent']}}"
        f"{totals['in']:>{col['in']}}"
        f"{totals['out']:>{col['out']}}"
        f"{totals['total']:>{col['total']}}"
        f"{totals['cache']:>{col['cache']}}"
        f"{totals['dur']:>{col['dur']}.1f}"
        f"{cost_tot:>{col['cost']}}"
    )
    print(f"{sep}\n")


# -----------------------------------------------------------------------------
# ENTRY POINT
#
# Aceita dois formatos:
#
#   1. Dois argumentos posicionais (URLs ou caminhos de arquivo):
#        python sdd-workflow.py URL_HISTORIA URL_CONSTITUICAO
#
#   2. Modo interativo (sem argumentos): solicita cada input separadamente.
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    # Força UTF-8 no stdout/stderr para evitar erros de encoding no Windows (cp1252)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    if len(sys.argv) == 3:
        historia = sys.argv[1]
        constituicao = sys.argv[2]
    else:
        if len(sys.argv) > 1:
            print("Uso: python sdd-workflow.py URL_HISTORIA URL_CONSTITUICAO")
            sys.exit(1)

        print("=== História ===")
        print("Cole a URL do GitHub ou o texto. Ctrl+Z+Enter (Win) / Ctrl+D (Unix) para confirmar:\n")
        historia = sys.stdin.read().strip()

        # Reconecta stdin ao terminal para poder ler a constituição
        sys.stdin = open("con", "r") if sys.platform == "win32" else open("/dev/tty", "r")

        print("\n=== Constituição ===")
        print("Cole a URL do GitHub ou o texto. Ctrl+Z+Enter (Win) / Ctrl+D (Unix) para confirmar:\n")
        constituicao = sys.stdin.read().strip()

    if not historia or not constituicao:
        print("É necessário fornecer tanto a história quanto a constituição.")
        sys.exit(1)

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Iniciando SDD Workflow (5 steps)...")
    if not os.environ.get("GITHUB_ACCESS_TOKEN"):
        print("  aviso: GITHUB_ACCESS_TOKEN nao definido — URLs do GitHub nao serao buscadas")
    print()

    # HITL nativo: o workflow roda até um step com requires_output_review pausar
    # (RunStatus.paused) após gerar o artefato. Resolvemos cada requisito pendente
    # via _prompt_reviewer e retomamos com acontinue_run(). Aprovar → confirm();
    # rejeitar → reject(feedback), que re-executa o step (on_reject=retry) com o
    # feedback em additional_data. O estado fica persistido em SqliteDb, então um
    # run pausado pode ser retomado depois por run_id, sem refazer os aprovados.
    #
    # arun/acontinue_run (async): necessário porque o step context usa MCPTools,
    # que é um context manager assíncrono. Os demais executors continuam síncronos
    # — o Agno mistura sync/async sob arun sem problema.
    async def _run_workflow():
        result = await sdd_workflow.arun(input={"historia": historia, "constituicao": constituicao})
        while result.is_paused:
            for req in result.active_step_requirements:
                if not req.needs_output_review:
                    continue
                decision = _prompt_reviewer(req.step_name or "step")
                if decision is None:
                    req.confirm()
                    _log(req.step_name or "step", "aprovado — avancando")
                else:
                    req.reject(feedback=decision)
                    _log(req.step_name or "step", "rejeitado — regenerando com feedback...")
            result = await sdd_workflow.acontinue_run(result)
        return result

    try:
        result = asyncio.run(_run_workflow())
    except Exception as e:
        print(f"\n[ERRO] Workflow cancelado: {e}", flush=True)
        os._exit(1)  # termina imediatamente — impede Agno de logar depois do nosso erro

    print(f"\nConcluido. Artefatos em: {OUTPUT_DIR.resolve()}")
    for fname in ["context.md", "spec-b.md", "spec-t.md", "plan.md", "tasks.md"]:
        path = OUTPUT_DIR / fname
        if path.exists():
            print(f"  {fname}  ({path.stat().st_size} bytes)")

    _print_metrics(result)
