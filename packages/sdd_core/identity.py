"""Identidade do dev + time (M4).

Usada pelo CLI ao falar com o registry (catálogo do time) e com o engine. No MVP a
identidade vem de variáveis de ambiente; um token opaco autentica e carrega o time.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Identity:
    dev_id: str
    team: str
    token: str = ""

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Identity:
        env = env if env is not None else dict(os.environ)
        return cls(
            dev_id=env.get("SDD_DEV_ID", "anonymous"),
            team=env.get("SDD_TEAM", "default"),
            token=env.get("SDD_TOKEN", ""),
        )

    def auth_headers(self) -> dict[str, str]:
        headers = {"X-SDD-Team": self.team, "X-SDD-Dev": self.dev_id}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers
