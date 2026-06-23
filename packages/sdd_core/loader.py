"""Carrega + valida o workflow JSON contra o schema, depois faz parse para os modelos.

Validação em duas camadas (ADR-2): JSON Schema (contrato) e Pydantic (runtime). Também
aplica a regra de segredo do ADR-4: um step `engine` não pode depender de `sensitive_inputs`.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import jsonschema

from sdd_core.models import Execution, WorkflowModel

_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "workflow.schema.json"


class WorkflowValidationError(ValueError):
    """JSON inválido contra o schema, ou viola uma regra semântica do runtime."""


@lru_cache(maxsize=1)
def _schema() -> dict:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def load(data: dict) -> WorkflowModel:
    """Valida um dict de workflow e devolve o modelo tipado."""
    try:
        jsonschema.validate(data, _schema())
    except jsonschema.ValidationError as e:
        raise WorkflowValidationError(f"schema: {e.message} em {list(e.absolute_path)}") from e

    wf = WorkflowModel.model_validate(data)
    _check_engine_secrets(wf)
    return wf


def load_path(path: str | Path) -> WorkflowModel:
    return load(json.loads(Path(path).read_text(encoding="utf-8")))


def _check_engine_secrets(wf: WorkflowModel) -> None:
    """ADR-4: step `engine` não recebe `sensitive_inputs` do dev."""
    secret_keys = set(wf.sensitive_inputs)
    for step in wf.steps:
        if step.execution is Execution.engine:
            leaked = secret_keys.intersection(step.inputs)
            if leaked:
                raise WorkflowValidationError(
                    f"step '{step.id}' é 'engine' mas depende de sensitive_inputs {sorted(leaked)} "
                    "— segredos do dev não cruzam para o engine (ADR-4). Use execution:'local'."
                )
