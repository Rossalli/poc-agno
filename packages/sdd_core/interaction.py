"""Política não-interativa (ADR-10): resolve pontos de pausa conforme `interaction`.

Pontos que exigiriam humano: gate HITL, check `on_fail:pause`, budget `pause-confirm`.
- ask  → comportamento interativo (o caller faz o prompt no TTY)
- auto → gate aprova; check pause vira fail; budget pause-confirm vira stop
- fail → aborta em qualquer ponto que exigiria humano
"""

from __future__ import annotations

from enum import Enum

from sdd_core.models import Interaction


class PausePoint(str, Enum):
    gate = "gate"
    check_pause = "check_pause"
    budget_pause = "budget_pause"


class Decision(str, Enum):
    ask = "ask"        # caller resolve interativamente
    approve = "approve"
    stop = "stop"      # encerra o run de forma controlada
    fail = "fail"      # aborta com erro


def decide(policy: Interaction, point: PausePoint) -> Decision:
    if policy is Interaction.ask:
        return Decision.ask
    if policy is Interaction.fail:
        return Decision.fail
    # auto
    if point is PausePoint.gate:
        return Decision.approve
    if point is PausePoint.budget_pause:
        return Decision.stop
    return Decision.fail  # check_pause em auto → trata como fail
