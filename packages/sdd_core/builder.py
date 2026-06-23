"""Builder JSON→Agno: monta um `Workflow` Agno a partir do WorkflowModel.

Cada step vira um executor genérico (ADR-1) que despacha local/engine, roda checks, contabiliza
custo (com budget gates), aplica a política de interação (ADR-10) e grava os artefatos no run
workspace. Gates HITL mapeiam para `requires_output_review` do Agno (ADR-5).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sdd_core.checks import run_check
from sdd_core.cost import CostLedger, StepCost
from sdd_core.dispatch import EngineClient, LocalRunner
from sdd_core.interaction import Decision, PausePoint, decide
from sdd_core.models import (
    Execution,
    Gate,
    GateType,
    OnExceed,
    OnFail,
    StepModel,
    WorkflowModel,
)
from sdd_core.run_step import StepResult

_H1 = re.compile(r"^# .+", re.MULTILINE)


def strip_preamble(text: str) -> str:
    m = _H1.search(text)
    return text[m.start():] if m else text


class BudgetStop(RuntimeError):
    """Sinaliza encerramento controlado do run por estouro de budget (on_exceed=stop)."""


class InteractionAbort(RuntimeError):
    """Aborta o run porque um ponto de pausa não pôde ser resolvido (interaction=fail)."""


@dataclass
class RunContext:
    run_id: str
    run_dir: Path
    workflow: WorkflowModel
    ledger: CostLedger
    local: LocalRunner
    engine: EngineClient | None = None
    workflow_inputs: dict[str, str] = field(default_factory=dict)
    # callback p/ pontos ASK (CLI injeta stdin; default auto-aprova p/ não-interativo)
    confirm_cb: Callable[[str], bool] = lambda _msg: True
    log: Callable[[str], None] = print


def gate_kwargs(gate: Gate) -> dict:
    """Mapeia o gate estruturado para os kwargs HITL do Agno (ADR-5)."""
    if gate.type is GateType.none:
        return {}
    from agno.workflow import OnReject

    return dict(
        requires_output_review=True,
        on_reject=OnReject(gate.on_reject.value),
        hitl_max_retries=gate.max_retries,
    )


def _collect_inputs(step: StepModel, ctx: RunContext) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in step.inputs:
        f = ctx.run_dir / name
        if f.exists():
            out[name] = f.read_text(encoding="utf-8")
        elif name in ctx.workflow_inputs:
            out[name] = str(ctx.workflow_inputs[name])
    return out


def _apply_checks(step: StepModel, content: str, ctx: RunContext) -> str | None:
    """Roda os checks. Devolve None se ok, ou "retry" se deve re-executar o step."""
    policy = ctx.workflow.step_interaction(step)
    for chk in step.checks:
        res = run_check(chk.name, content)
        if res.passed:
            continue
        if chk.on_fail is OnFail.warning:
            ctx.log(f"[check] {chk.name}: {res.detail} (warning)")
        elif chk.on_fail is OnFail.retry:
            return "retry"
        elif chk.on_fail is OnFail.pause:
            d = decide(policy, PausePoint.check_pause)
            if d is Decision.ask and ctx.confirm_cb(f"check '{chk.name}' falhou: {res.detail}. Continuar?"):
                ctx.log(f"[check] {chk.name}: aprovado manualmente")
            else:
                raise InteractionAbort(f"check '{chk.name}' falhou: {res.detail}")
    return None


def _apply_budget(step: StepModel, result: StepResult, attempt: int, ctx: RunContext) -> None:
    verdicts = ctx.ledger.account(
        StepCost(step.id, result.model_id, result.usage, result.cost_usd,
                 result.duration_s, attempt)
    )
    policy = ctx.workflow.step_interaction(step)
    for v in verdicts:
        if v.action is OnExceed.warning:
            ctx.log(f"[budget] {v.scope}: {v.detail} (warning)")
        elif v.action is OnExceed.stop:
            raise BudgetStop(f"{v.scope}: {v.detail}")
        elif v.action is OnExceed.pause_confirm:
            d = decide(policy, PausePoint.budget_pause)
            if d is Decision.ask and ctx.confirm_cb(f"budget {v.scope}: {v.detail}. Continuar?"):
                ctx.log(f"[budget] {v.scope}: aprovado manualmente")
            else:
                raise BudgetStop(f"{v.scope}: {v.detail}")


def make_executor(step: StepModel, ctx: RunContext):
    async def executor(si):
        from agno.workflow import StepOutput

        feedback = ""
        if getattr(si, "additional_data", None):
            feedback = si.additional_data.get("rejection_feedback", "") or ""
        inputs = _collect_inputs(step, ctx)

        max_attempts = 1 + max(c.max_retries for c in step.checks) if step.checks else 1
        last_content = ""
        for attempt in range(1, max_attempts + 1):
            if step.execution is Execution.local:
                result = await ctx.local.run(step, inputs, feedback)
            else:
                if ctx.engine is None:
                    raise RuntimeError(f"step '{step.id}' é engine mas nenhum EngineClient configurado")
                result = await ctx.engine.execute(step, inputs, feedback)

            if not result.ok:
                raise RuntimeError(f"[{step.id}] {result.error}")

            content = strip_preamble(result.content)
            if not content.strip():
                raise RuntimeError(f"[{step.id}] agente retornou conteúdo vazio")

            _apply_budget(step, result, attempt, ctx)
            last_content = content
            if _apply_checks(step, content, ctx) != "retry":
                break
            ctx.log(f"[{step.id}] check pediu retry (tentativa {attempt}/{max_attempts})")

        for name in step.outputs:
            (ctx.run_dir / name).write_text(last_content, encoding="utf-8")
        ctx.log(f"[{step.id}] ok -> {', '.join(step.outputs)} ({len(last_content)} chars)")
        return StepOutput(content=last_content)

    return executor


def build(workflow: WorkflowModel, ctx: RunContext):
    """Constrói o `Workflow` Agno pronto para `arun`."""
    from agno.db.sqlite import SqliteDb
    from agno.workflow import OnError, Step, Workflow

    steps = []
    for s in workflow.steps:
        steps.append(
            Step(
                name=s.id,
                executor=make_executor(s, ctx),
                description=f"step {s.id} ({s.execution.value})",
                max_retries=0,
                on_error=OnError.fail,
                **gate_kwargs(s.gate),
            )
        )

    db = SqliteDb(db_file=str(ctx.run_dir / "state.db"))
    return Workflow(name=workflow.name, db=db, steps=steps)


__all__ = ["RunContext", "build", "gate_kwargs", "strip_preamble", "BudgetStop", "InteractionAbort"]
