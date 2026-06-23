import pytest

from sdd_registry.merge import OverlayLimitError, merge

BASE = {
    "schema_version": 1, "kind": "workflow", "name": "b",
    "limits": {"per_step": {"max_cost_usd": 5}, "per_run": {"max_cost_usd": 20}},
    "steps": [{"id": "spec", "execution": "local", "outputs": ["spec.md"],
               "model": {"name": "opus"}}],
}


def test_override_model():
    out = merge(BASE, {"step_overrides": {"spec": {"model": {"name": "sonnet"}}}})
    assert out["steps"][0]["model"]["name"] == "sonnet"


def test_append_extra_step_and_inputs():
    out = merge(BASE, {
        "extra_steps": [{"id": "tasks", "execution": "local", "outputs": ["tasks.md"],
                         "model": {"name": "sonnet"}}],
        "extra_inputs": {"branch": None},
    })
    assert [s["id"] for s in out["steps"]] == ["spec", "tasks"]
    assert "branch" in out["inputs"]


def test_override_missing_step_rejected():
    with pytest.raises(OverlayLimitError):
        merge(BASE, {"step_overrides": {"ghost": {"model": {"name": "sonnet"}}}})


def test_overlay_cannot_raise_budget():
    with pytest.raises(OverlayLimitError, match="excede"):
        merge(BASE, {"limits": {"per_run": {"max_cost_usd": 100}}})


def test_overlay_can_tighten_budget():
    out = merge(BASE, {"limits": {"per_run": {"max_cost_usd": 10}}})
    assert out["limits"]["per_run"]["max_cost_usd"] == 10
