"""Perfil de providers/chaves disponíveis num ambiente de execução (ADR-9).

O mesmo alias resolve para providers diferentes conforme o ambiente: o harness local usa
as chaves do dev; o engine usa as corporativas. Este módulo apenas descobre quais providers
têm credencial presente no ambiente atual.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

_PROVIDER_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
}


@dataclass(frozen=True)
class EnvProfile:
    """Quais providers estão utilizáveis aqui (têm chave) e um rótulo do ambiente."""

    label: str  # "local" | "engine"
    available_providers: frozenset[str]

    def has(self, provider: str) -> bool:
        return provider in self.available_providers


def discover(label: str, env: dict[str, str] | None = None) -> EnvProfile:
    env = env if env is not None else dict(os.environ)
    available = {p for p, var in _PROVIDER_ENV.items() if env.get(var)}
    return EnvProfile(label=label, available_providers=frozenset(available))
