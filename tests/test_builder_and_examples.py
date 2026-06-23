from pathlib import Path

from sdd_core.builder import RunContext, build, gate_kwargs
from sdd_core.cost import CostLedger
from sdd_core.dispatch import LocalRunner
from sdd_core.env_profile import EnvProfile
from sdd_core.loader import load_path
from sdd_core.models import Gate, GateType, OnReject

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_examples_validate():
    for f in ("sdd-padrao.json", "sdd-split-demo.json"):
        wf = load_path(EXAMPLES / f)
        assert wf.steps


def test_gate_kwargs_none_is_empty():
    assert gate_kwargs(Gate(type=GateType.none)) == {}


def test_gate_kwargs_review_maps_agno():
    kw = gate_kwargs(Gate(type=GateType.review, on_reject=OnReject.retry, max_retries=2))
    assert kw["requires_output_review"] is True and kw["hitl_max_retries"] == 2


def test_build_produces_workflow_with_steps(tmp_path):
    wf = load_path(EXAMPLES / "sdd-padrao.json")
    profile = EnvProfile("local", frozenset({"anthropic"}))
    ctx = RunContext(
        run_id="t", run_dir=tmp_path, workflow=wf, ledger=CostLedger(limits=wf),
        local=LocalRunner(profile, None, wf.requirements),
    )
    obj = build(wf, ctx)
    assert obj.name == "sdd-padrao"
    assert [s.name for s in obj.steps] == ["context", "spec", "plan", "tasks"]


def test_split_demo_has_engine_step():
    wf = load_path(EXAMPLES / "sdd-split-demo.json")
    execs = {s.id: s.execution.value for s in wf.steps}
    assert execs == {"context": "local", "spec": "engine"}
