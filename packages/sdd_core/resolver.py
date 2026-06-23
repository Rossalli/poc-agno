"""Resolução de alias → modelo concreto, *late-bound* por ambiente (ADR-9).

O registry é a fonte da verdade do mapa de aliases/capabilities; aqui a resolução final
acontece no local de execução: escolhe o primeiro candidato cujo provider tem chave no
`EnvProfile` e que satisfaz as capabilities e o `min_context_tokens` exigidos. Falha clara
se nenhum candidato disponível serve (AT-6).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sdd_core.env_profile import EnvProfile


@dataclass(frozen=True)
class Candidate:
    provider: str
    model_id: str
    capabilities: frozenset[str]
    context_window: int


@dataclass(frozen=True)
class ResolvedModel:
    alias: str
    provider: str
    model_id: str


# Mapa default de aliases. O registry pode fornecer o seu (mesmo formato) via `table=`.
DEFAULT_ALIAS_TABLE: dict[str, list[Candidate]] = {
    "opus": [
        Candidate("anthropic", "claude-opus-4-8",
                  frozenset({"tool_use", "extended_thinking", "mcp_use"}), 200_000),
    ],
    "sonnet": [
        Candidate("anthropic", "claude-sonnet-4-6",
                  frozenset({"tool_use", "extended_thinking", "mcp_use"}), 200_000),
        Candidate("openai", "gpt-4o",
                  frozenset({"tool_use", "mcp_use"}), 128_000),
    ],
    "haiku": [
        Candidate("anthropic", "claude-haiku-4-5",
                  frozenset({"tool_use", "mcp_use"}), 200_000),
    ],
}


class CapabilityError(ValueError):
    """Nenhum provider disponível no ambiente satisfaz o alias + restrições."""


@dataclass
class Resolver:
    profile: EnvProfile
    table: dict[str, list[Candidate]] = field(default_factory=lambda: DEFAULT_ALIAS_TABLE)

    def resolve(self, alias: str, required_caps: frozenset[str], min_context: int) -> ResolvedModel:
        candidates = self.table.get(alias)
        if not candidates:
            raise CapabilityError(f"alias '{alias}' desconhecido")

        reasons: list[str] = []
        for c in candidates:
            if not self.profile.has(c.provider):
                reasons.append(f"{c.provider}: sem chave em '{self.profile.label}'")
                continue
            missing = required_caps - c.capabilities
            if missing:
                reasons.append(f"{c.model_id}: faltam capabilities {sorted(missing)}")
                continue
            if c.context_window < min_context:
                reasons.append(f"{c.model_id}: context {c.context_window} < {min_context}")
                continue
            return ResolvedModel(alias=alias, provider=c.provider, model_id=c.model_id)

        raise CapabilityError(
            f"alias '{alias}' não resolvível em '{self.profile.label}': " + "; ".join(reasons)
        )


def build_agno_model(resolved: ResolvedModel, *, extended_thinking: bool = False, **kwargs):
    """Instancia a classe de modelo Agno conforme o provider resolvido."""
    if resolved.provider == "anthropic":
        from agno.models.anthropic import Claude

        kwargs.setdefault("cache_system_prompt", True)
        return Claude(id=resolved.model_id, **kwargs)
    if resolved.provider == "openai":
        from agno.models.openai import OpenAIChat

        return OpenAIChat(id=resolved.model_id, **kwargs)
    raise CapabilityError(f"provider '{resolved.provider}' sem binding Agno")
