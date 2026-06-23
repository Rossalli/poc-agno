"""Engine FastAPI: executa UM step `engine` via `sdd_core.run_step` (ADR-7), chaves corp.

Stateless por step (ADR-4): recebe step+inputs+requirements no payload, devolve artefato +
métricas. Revalida limites como defesa em profundidade. Nunca recebe `sensitive_inputs` (ADR-4).
"""

from __future__ import annotations

from dotenv import load_dotenv
from fastapi import Depends, FastAPI

from sdd_core.env_profile import discover
from sdd_core.models import Requirements, StepModel
from sdd_core.run_step import run_step
from sdd_core.secrets import SecretBag
from sdd_engine.auth import require_auth

load_dotenv(override=True)  # chaves corporativas do engine via .env

app = FastAPI(title="SDD Engine")


@app.get("/health")
def health() -> dict:
    profile = discover("engine")
    return {"ok": True, "providers": sorted(profile.available_providers)}


@app.post("/steps/execute", dependencies=[Depends(require_auth)])
async def execute_step(payload: dict) -> dict:
    step = StepModel.model_validate(payload["step"])
    inputs = payload.get("inputs", {})
    feedback = payload.get("feedback", "")
    requirements = Requirements.model_validate(payload.get("requirements", {}))

    profile = discover("engine")  # resolve contra chaves corporativas (ADR-9)
    result = await run_step(step, inputs, feedback, profile, SecretBag(), requirements)

    return {
        "content": result.content,
        "ok": result.ok,
        "error": result.error,
        "model_id": result.model_id,
        "duration_s": result.duration_s,
        "cost_usd": result.cost_usd,
        "usage": {
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "cache_write_tokens": result.usage.cache_write_tokens,
            "cache_read_tokens": result.usage.cache_read_tokens,
        },
    }
