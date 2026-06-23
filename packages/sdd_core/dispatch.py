"""Dispatch do step por `execution`: local (in-process) ou engine (HTTP) — ADR-1.

Ambos os caminhos terminam na MESMA `run_step`: o `LocalRunner` a chama em processo; o
`EngineClient` faz HTTP para o engine, que a chama server-side. O builder escolhe por
`step.execution`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from sdd_core.cost import TokenUsage
from sdd_core.env_profile import EnvProfile
from sdd_core.models import Requirements, StepModel
from sdd_core.run_step import StepResult, run_step
from sdd_core.secrets import SecretBag


class LocalRunner:
    """Executa o step no harness local (chaves/skills do dev)."""

    def __init__(self, profile: EnvProfile, secrets: SecretBag, requirements: Requirements):
        self.profile = profile
        self.secrets = secrets
        self.requirements = requirements

    async def run(self, step: StepModel, inputs: dict[str, str], feedback: str) -> StepResult:
        return await run_step(step, inputs, feedback, self.profile, self.secrets, self.requirements)


@dataclass
class EngineClient:
    """Executa o step `engine` via API. Artefatos trafegam no payload (ADR-4); sem segredos."""

    base_url: str
    headers: dict[str, str]
    requirements: dict = field(default_factory=dict)
    timeout: float = 180.0

    async def execute(self, step: StepModel, inputs: dict[str, str], feedback: str) -> StepResult:
        payload = {
            "step": step.model_dump(mode="json"),
            "inputs": inputs,
            "feedback": feedback,
            "requirements": self.requirements,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    f"{self.base_url}/steps/execute", json=payload, headers=self.headers
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as e:
            return StepResult("", TokenUsage(), 0.0, "", ok=False, error=f"engine: {e}")

        u = data.get("usage", {})
        return StepResult(
            content=data.get("content", ""),
            usage=TokenUsage(u.get("input_tokens", 0), u.get("output_tokens", 0),
                             u.get("cache_write_tokens", 0), u.get("cache_read_tokens", 0)),
            duration_s=data.get("duration_s", 0.0),
            model_id=data.get("model_id", ""),
            ok=data.get("ok", True),
            error=data.get("error", ""),
            cost_usd=data.get("cost_usd"),
        )
