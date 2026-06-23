"""Unidade de execução compartilhada (ADR-7).

`run_step` monta um `Agent` Agno (resolver→modelo, skills, instruções) e o executa. O CLI a
chama para steps `local`; o engine a chama no handler HTTP para steps `engine` — mesma lógica,
locais diferentes. Não depende de stdin nem de HTTP (fronteiras limpas).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter

from sdd_core.cost import TokenUsage, estimate_cost
from sdd_core.env_profile import EnvProfile
from sdd_core.models import Requirements, StepModel
from sdd_core.resolver import Resolver, build_agno_model
from sdd_core.secrets import SecretBag


@dataclass
class StepResult:
    content: str
    usage: TokenUsage
    duration_s: float
    model_id: str
    ok: bool = True
    error: str = ""
    cost_usd: float | None = field(default=None)


def _build_prompt(step: StepModel, inputs: dict[str, str], feedback: str) -> str:
    parts: list[str] = []
    if step.prompt:
        parts.append(step.prompt)
    elif step.uses.skills:
        parts.append(
            "Carregue a skill apropriada via get_skill_reference antes de gerar e siga seu checklist."
        )
    for name, content in inputs.items():
        parts.append(f"# {name}\n\n{content}")
    if feedback:
        parts.append(f"# Reviewer Feedback (apply to this revision)\n\n{feedback}")
    parts.append("Produza o artefato final em Markdown, começando pelo heading H1.")
    return "\n\n".join(parts)


def _extract_usage(metrics) -> TokenUsage:
    if not metrics:
        return TokenUsage()

    def g(attr: str) -> int:
        return getattr(metrics, attr, 0) or 0

    return TokenUsage(g("input_tokens"), g("output_tokens"),
                      g("cache_write_tokens"), g("cache_read_tokens"))


async def run_step(
    step: StepModel,
    inputs: dict[str, str],
    feedback: str,
    profile: EnvProfile,
    secrets: SecretBag,
    requirements: Requirements,
) -> StepResult:
    """Resolve o modelo no ambiente, monta o Agent, executa e devolve conteúdo + métricas."""
    from agno.agent import Agent
    from agno.run.base import RunStatus

    spec = step.model
    if spec is None:
        return StepResult("", TokenUsage(), 0.0, "", ok=False,
                          error=f"step '{step.id}' sem model")

    resolver = Resolver(profile)
    try:
        resolved = resolver.resolve(
            spec.name, frozenset(requirements.capabilities), requirements.min_context_tokens
        )
    except Exception as e:  # CapabilityError u outras
        return StepResult("", TokenUsage(), 0.0, "", ok=False, error=str(e))

    model = build_agno_model(resolved, extended_thinking=spec.extended_thinking)

    skills = None
    if step.uses.skills:
        try:
            from agno.skills import Skills
            from agno.skills.loaders import LocalSkills

            skills = Skills(loaders=[LocalSkills("skills/")])
        except Exception:
            skills = None

    agent = Agent(name=f"{step.id}-agent", model=model, skills=skills,
                  instructions="Você executa um step de um workflow de SDD.")

    prompt = _build_prompt(step, inputs, feedback)
    t0 = perf_counter()
    try:
        result = await agent.arun(prompt)
    except Exception as e:
        return StepResult("", TokenUsage(), perf_counter() - t0, resolved.model_id,
                          ok=False, error=f"falha no agente: {e}")
    dur = perf_counter() - t0

    if getattr(result, "status", None) == RunStatus.error:
        return StepResult("", TokenUsage(), dur, resolved.model_id, ok=False,
                          error=str(result.content or "agente retornou erro"))

    usage = _extract_usage(getattr(result, "metrics", None))
    content = str(result.content or "")
    return StepResult(content, usage, dur, resolved.model_id,
                      cost_usd=estimate_cost(resolved.model_id, usage))
