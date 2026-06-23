from sdd_core.interaction import Decision, PausePoint, decide
from sdd_core.models import Interaction


def test_ask_always_asks():
    for p in PausePoint:
        assert decide(Interaction.ask, p) is Decision.ask


def test_fail_always_fails():
    for p in PausePoint:
        assert decide(Interaction.fail, p) is Decision.fail


def test_auto_gate_approves():
    assert decide(Interaction.auto, PausePoint.gate) is Decision.approve


def test_auto_budget_stops():
    assert decide(Interaction.auto, PausePoint.budget_pause) is Decision.stop


def test_auto_check_pause_fails():
    assert decide(Interaction.auto, PausePoint.check_pause) is Decision.fail
