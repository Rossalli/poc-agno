from sdd_core.cost import CostLedger, StepCost, TokenUsage, estimate_cost
from sdd_core.models import OnExceed, WorkflowModel


def _wf(per_step=None, per_run=None):
    limits = {}
    if per_step:
        limits["per_step"] = per_step
    if per_run:
        limits["per_run"] = per_run
    return WorkflowModel.model_validate({
        "schema_version": 1, "kind": "workflow", "name": "t", "limits": limits,
        "steps": [{"id": "a", "execution": "local", "outputs": ["a.md"], "model": {"name": "sonnet"}}],
    })


def test_estimate_cost_known_model():
    c = estimate_cost("claude-sonnet-4-6", TokenUsage(input_tokens=1_000_000))
    assert c == 3.00


def test_estimate_cost_unknown_model_none():
    assert estimate_cost("mistral-large", TokenUsage(input_tokens=1000)) is None


def test_per_step_budget_warning():
    led = CostLedger(limits=_wf(per_step={"max_cost_usd": 0.001, "on_exceed": "warning"}))
    v = led.account(StepCost("a", "claude-opus-4-8", TokenUsage(output_tokens=1000), cost_usd=0.075))
    assert v and v[0].scope == "per_step" and v[0].action is OnExceed.warning


def test_per_run_budget_stop_accumulates_attempts():
    led = CostLedger(limits=_wf(per_run={"max_cost_usd": 0.10, "on_exceed": "stop"}))
    led.account(StepCost("a", "m", TokenUsage(), cost_usd=0.06, attempt=1))
    v = led.account(StepCost("a", "m", TokenUsage(), cost_usd=0.06, attempt=2))
    assert v and v[0].scope == "per_run" and v[0].action is OnExceed.stop
    assert round(led.total_usd, 2) == 0.12
