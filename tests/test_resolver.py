import pytest

from sdd_core.env_profile import EnvProfile
from sdd_core.resolver import CapabilityError, Resolver


def _profile(*providers, label="local"):
    return EnvProfile(label=label, available_providers=frozenset(providers))


def test_resolves_to_available_provider():
    r = Resolver(_profile("anthropic"))
    res = r.resolve("opus", frozenset({"tool_use"}), 0)
    assert res.provider == "anthropic" and res.model_id == "claude-opus-4-8"


def test_falls_through_to_second_candidate_when_no_key():
    # sonnet tem anthropic e openai; sem chave anthropic, cai no openai
    r = Resolver(_profile("openai"))
    res = r.resolve("sonnet", frozenset({"tool_use"}), 0)
    assert res.provider == "openai"


def test_capability_missing_fails():
    r = Resolver(_profile("openai"))
    with pytest.raises(CapabilityError):
        r.resolve("sonnet", frozenset({"extended_thinking"}), 0)  # openai candidate não tem


def test_min_context_filters():
    r = Resolver(_profile("openai"))
    with pytest.raises(CapabilityError):
        r.resolve("sonnet", frozenset({"tool_use"}), 200_000)  # gpt-4o = 128k


def test_unknown_alias():
    with pytest.raises(CapabilityError):
        Resolver(_profile("anthropic")).resolve("zzz", frozenset(), 0)
