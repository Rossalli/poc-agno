"""Registry FastAPI: plataforma publica base; TL habilita/customiza; CLI busca resolvido.

Governança (AT-3): `/resolved` só responde se o workflow está habilitado para o time.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, Header, HTTPException

from sdd_core.loader import WorkflowValidationError, load
from sdd_registry.aliases import UnknownAliasError, validate_aliases
from sdd_registry.merge import OverlayLimitError, merge
from sdd_registry.store import Store

app = FastAPI(title="SDD Registry")
_store = Store(os.environ.get("SDD_REGISTRY_DB", "registry.db"))


def store() -> Store:
    return _store


@app.post("/workflows")
def publish(doc: dict) -> dict:
    """Plataforma publica/atualiza uma base. Valida schema + aliases antes de aceitar."""
    try:
        wf = load(doc)
        validate_aliases(doc)
    except (WorkflowValidationError, UnknownAliasError) as e:
        raise HTTPException(422, str(e)) from e
    store().publish_base(wf.name, doc)
    return {"published": wf.name, "version": wf.version}


@app.post("/teams/{team}/workflows/{name}/enable")
def enable(team: str, name: str) -> dict:
    if store().get_base(name) is None:
        raise HTTPException(404, f"base '{name}' não publicada")
    store().enable(team, name)
    return {"enabled": name, "team": team}


@app.put("/teams/{team}/workflows/{name}/overlay")
def set_overlay(team: str, name: str, overlay: dict) -> dict:
    base = store().get_base(name)
    if base is None:
        raise HTTPException(404, f"base '{name}' não publicada")
    try:
        merge(base, overlay)  # valida limites já na gravação (FR-12)
    except OverlayLimitError as e:
        raise HTTPException(422, str(e)) from e
    store().set_overlay(team, name, overlay)
    return {"overlay_set": name, "team": team}


@app.get("/teams/{team}/workflows")
def list_workflows(team: str) -> list[dict]:
    out = []
    for name in store().list_enabled(team):
        base = store().get_base(name) or {}
        out.append({"name": name, "version": base.get("version", "?"),
                    "description": base.get("description", "")})
    return out


@app.get("/teams/{team}/workflows/{name}/resolved")
def resolved(team: str, name: str, x_sdd_dev: str = Header(default="anonymous")) -> dict:
    if not store().is_enabled(team, name):
        raise HTTPException(404, f"'{name}' não habilitado para o time '{team}'")
    base = store().get_base(name)
    if base is None:
        raise HTTPException(404, f"base '{name}' não publicada")
    overlay = store().get_overlay(team, name)
    try:
        merged = merge(base, overlay)
        load(merged)  # revalida o resultado
        validate_aliases(merged)
    except (OverlayLimitError, WorkflowValidationError, UnknownAliasError) as e:
        raise HTTPException(422, str(e)) from e
    return merged
