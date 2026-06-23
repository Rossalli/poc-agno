import pytest

from sdd_core.loader import WorkflowValidationError, load
from sdd_core.models import GateType, OnReject


def _wf(**over):
    base = {
        "schema_version": 1, "kind": "workflow", "name": "t",
        "steps": [{"id": "a", "execution": "local", "outputs": ["a.md"],
                   "model": {"name": "sonnet"}}],
    }
    base.update(over)
    return base


def test_valid_loads():
    wf = load(_wf())
    assert wf.name == "t" and wf.steps[0].id == "a"


def test_hma_compat_normalizes_to_review():
    wf = load(_wf(steps=[{"id": "s", "execution": "local", "outputs": ["s.md"],
                          "gate": "hma", "model": {"name": "opus"}}]))
    g = wf.steps[0].gate
    assert g.type is GateType.review and g.on_reject is OnReject.retry and g.max_retries == 3


def test_gate_object():
    wf = load(_wf(steps=[{"id": "s", "execution": "local", "outputs": ["s.md"],
                          "gate": {"type": "review", "on_reject": "skip", "max_retries": 1},
                          "model": {"name": "opus"}}]))
    assert wf.steps[0].gate.on_reject is OnReject.skip


def test_unknown_field_rejected():
    with pytest.raises(WorkflowValidationError):
        load(_wf(bogus=1))


def test_engine_step_cannot_use_secret():
    data = _wf(
        sensitive_inputs={"token": None},
        steps=[{"id": "s", "execution": "engine", "outputs": ["s.md"],
                "inputs": ["token"], "model": {"name": "opus"}}],
    )
    with pytest.raises(WorkflowValidationError, match="sensitive_inputs"):
        load(data)
