import pytest
from fastapi.testclient import TestClient

import sdd_registry.app as appmod
from sdd_registry.store import Store

BASE = {
    "schema_version": 1, "kind": "workflow", "name": "sdd-padrao", "version": "1.0.0",
    "description": "demo",
    "limits": {"per_run": {"max_cost_usd": 20}},
    "steps": [{"id": "spec", "execution": "local", "outputs": ["spec.md"],
               "model": {"name": "opus"}}],
}


@pytest.fixture
def client(tmp_path):
    appmod._store = Store(str(tmp_path / "reg.db"))
    return TestClient(appmod.app)


def test_publish_then_resolve_requires_enable(client):
    assert client.post("/workflows", json=BASE).status_code == 200
    # não habilitado → 404 (governança AT-3)
    assert client.get("/teams/squad-a/workflows/sdd-padrao/resolved").status_code == 404
    # habilita → resolve
    assert client.post("/teams/squad-a/workflows/sdd-padrao/enable").status_code == 200
    r = client.get("/teams/squad-a/workflows/sdd-padrao/resolved")
    assert r.status_code == 200 and r.json()["name"] == "sdd-padrao"


def test_overlay_applies_in_resolved(client):
    client.post("/workflows", json=BASE)
    client.post("/teams/squad-a/workflows/sdd-padrao/enable")
    client.put("/teams/squad-a/workflows/sdd-padrao/overlay",
               json={"step_overrides": {"spec": {"model": {"name": "sonnet"}}}})
    out = client.get("/teams/squad-a/workflows/sdd-padrao/resolved").json()
    assert out["steps"][0]["model"]["name"] == "sonnet"


def test_overlay_exceeding_budget_rejected(client):
    client.post("/workflows", json=BASE)
    client.post("/teams/squad-a/workflows/sdd-padrao/enable")
    r = client.put("/teams/squad-a/workflows/sdd-padrao/overlay",
                   json={"limits": {"per_run": {"max_cost_usd": 999}}})
    assert r.status_code == 422


def test_list_only_enabled(client):
    client.post("/workflows", json=BASE)
    assert client.get("/teams/squad-a/workflows").json() == []
    client.post("/teams/squad-a/workflows/sdd-padrao/enable")
    names = [w["name"] for w in client.get("/teams/squad-a/workflows").json()]
    assert names == ["sdd-padrao"]
