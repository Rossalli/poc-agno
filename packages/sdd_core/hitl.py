"""Loop de revisão humana e driver de pausa/resume (porta de _prompt_reviewer da POC).

O gate HITL pausa o Workflow (`requires_output_review`). Aqui resolvemos cada pausa conforme
a política de interação (ADR-10): `ask` pergunta no TTY; `auto` aprova; `fail` aborta.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from sdd_core.interaction import Decision, PausePoint, decide
from sdd_core.models import Interaction, WorkflowModel

# reviewer: (step_name) -> None (aprova) | str (feedback p/ reject); pode levantar p/ cancelar.
Reviewer = Callable[[str], str | None]


def prompt_reviewer_tty(step_name: str, artifact_path: Path | None) -> str | None:
    if artifact_path:
        print(f"\n[REVISÃO] '{step_name}' gerou: {artifact_path.resolve()}")
    print("  [a] aprovar  [r] rejeitar+feedback  [q] cancelar")
    while True:
        try:
            choice = input("  escolha [a/r/q]: ").strip().lower()
        except (EOFError, KeyboardInterrupt) as e:
            raise RuntimeError(f"[{step_name}] cancelado pelo revisor") from e
        if choice == "a":
            return None
        if choice == "r":
            fb = input("  feedback: ").strip()
            if fb:
                return fb
            print("  feedback vazio — tente de novo.")
        elif choice == "q":
            raise RuntimeError(f"[{step_name}] cancelado pelo revisor")
        else:
            print("  opção inválida.")


def make_reviewer(
    workflow: WorkflowModel,
    run_dir: Path,
    *,
    tty: Callable[[str, Path | None], str | None] = prompt_reviewer_tty,
) -> Reviewer:
    """Cria o reviewer respeitando a política de interação por step (ADR-10)."""
    by_id = {s.id: s for s in workflow.steps}
    artifact = {s.id: (s.outputs[0] if s.outputs else None) for s in workflow.steps}

    def reviewer(step_name: str) -> str | None:
        step = by_id.get(step_name)
        policy = workflow.step_interaction(step) if step else Interaction.ask
        d = decide(policy, PausePoint.gate)
        if d is Decision.approve:
            return None
        if d is Decision.fail:
            raise RuntimeError(f"[{step_name}] gate exige humano mas interaction=fail")
        path = run_dir / artifact[step_name] if step and artifact.get(step_name) else None
        return tty(step_name, path)

    return reviewer


async def run_workflow(workflow_obj, input: dict, reviewer: Reviewer):
    """Roda o Workflow Agno resolvendo cada pausa de output-review via `reviewer`."""
    result = await workflow_obj.arun(input=input)
    while getattr(result, "is_paused", False):
        for req in result.active_step_requirements:
            if not getattr(req, "needs_output_review", False):
                continue
            decision = reviewer(req.step_name or "step")
            if decision is None:
                req.confirm()
            else:
                req.reject(feedback=decision)
        result = await workflow_obj.acontinue_run(result)
    return result
