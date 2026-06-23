"""Cliente HTTP do registry (catálogo + workflow resolvido). Envia identidade/time (M4)."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

from sdd_core.identity import Identity


@dataclass
class RegistryClient:
    base_url: str
    identity: Identity
    timeout: float = 30.0

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> RegistryClient:
        env = env if env is not None else dict(os.environ)
        return cls(
            base_url=env.get("SDD_REGISTRY_URL", "http://localhost:8001"),
            identity=Identity.from_env(env),
        )

    def list_workflows(self) -> list[dict]:
        with httpx.Client(timeout=self.timeout) as c:
            r = c.get(f"{self.base_url}/teams/{self.identity.team}/workflows",
                      headers=self.identity.auth_headers())
            r.raise_for_status()
            return r.json()

    def get_resolved(self, name: str) -> dict:
        """Workflow resolvido (base+overlay merge + restrições) para o time do dev (ADR-3)."""
        with httpx.Client(timeout=self.timeout) as c:
            r = c.get(f"{self.base_url}/teams/{self.identity.team}/workflows/{name}/resolved",
                      headers=self.identity.auth_headers())
            if r.status_code == 404:
                raise LookupError(f"workflow '{name}' não está no catálogo do time '{self.identity.team}'")
            r.raise_for_status()
            return r.json()
