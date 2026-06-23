"""Mapa de aliases/capabilities — fonte da verdade das restrições (ADR-9).

A resolução final alias→modelo é late-bound no ambiente de execução; o registry só **valida**
que os aliases referenciados existem e devolve o mapa de restrições. No MVP reaproveita o mapa
default do `sdd_core.resolver`.
"""

from __future__ import annotations

from sdd_core.resolver import DEFAULT_ALIAS_TABLE


class UnknownAliasError(ValueError):
    pass


def known_aliases() -> set[str]:
    return set(DEFAULT_ALIAS_TABLE)


def validate_aliases(workflow: dict) -> None:
    """Garante que todo step.model.name é um alias conhecido."""
    valid = known_aliases()
    for step in workflow.get("steps", []):
        model = step.get("model") or {}
        alias = model.get("name")
        if alias and alias not in valid:
            raise UnknownAliasError(f"step '{step.get('id')}' usa alias desconhecido '{alias}'")


def restrictions(workflow: dict) -> dict:
    """Restrições que viajam ao ambiente (capabilities/context) — o resolver valida lá."""
    req = workflow.get("requirements", {})
    return {
        "capabilities": req.get("capabilities", []),
        "min_context_tokens": req.get("min_context_tokens", 0),
    }
