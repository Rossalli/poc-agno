"""Merge base + overlay com validação de limites (ADR-3, FR-12).

Overlay do TL = `{step_overrides, extra_steps, extra_inputs, limits}`. O TL pode sobrescrever
`model`/`gate`/`limits` por step e adicionar steps/inputs, mas **não pode exceder** os caps de
budget da base (defesa: o engine revalida).
"""

from __future__ import annotations

import json


class OverlayLimitError(ValueError):
    """Overlay viola um limite definido pela base (plataforma)."""


def _clone(doc: dict) -> dict:
    return json.loads(json.dumps(doc))


def merge(base: dict, overlay: dict) -> dict:
    merged = _clone(base)

    overrides = overlay.get("step_overrides", {})
    by_id = {s["id"]: s for s in merged.get("steps", [])}
    for step_id, patch in overrides.items():
        if step_id not in by_id:
            raise OverlayLimitError(f"step_override para id inexistente: '{step_id}'")
        for key in ("model", "gate", "limits", "interaction", "uses"):
            if key in patch:
                by_id[step_id][key] = patch[key]

    for extra in overlay.get("extra_steps", []):
        merged.setdefault("steps", []).append(extra)

    if overlay.get("extra_inputs"):
        merged.setdefault("inputs", {}).update(overlay["extra_inputs"])

    if "limits" in overlay:
        merged["limits"] = {**merged.get("limits", {}), **overlay["limits"]}

    assert_within_limits(merged, base)
    return merged


def _cap(doc: dict, level: str, key: str) -> float | None:
    return doc.get("limits", {}).get(level, {}).get(key)


def assert_within_limits(merged: dict, base: dict) -> None:
    """Caps de custo do merged não podem exceder os da base (overlay só aperta)."""
    for level in ("per_step", "per_run"):
        base_cap = _cap(base, level, "max_cost_usd")
        new_cap = _cap(merged, level, "max_cost_usd")
        if base_cap is not None and (new_cap is None or new_cap > base_cap):
            raise OverlayLimitError(
                f"overlay {level}.max_cost_usd={new_cap} excede o cap da base {base_cap}"
            )
