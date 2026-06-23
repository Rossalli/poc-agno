"""Catálogo declarativo de checks aplicados ao output de um step (ADR-8).

Porta os post-hooks da POC para forma de dados: `sensitive_content` (PII) e `language`
(o output não deve conter o preâmbulo de chain-of-thought / deve ser Markdown coerente).
Cada check devolve um CheckResult; o runtime aplica o `on_fail` (pause/retry/warning).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

_PII = re.compile(
    r"("
    r"\d{4}[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}"          # cartão
    r"|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"  # e-mail
    r"|\d{3}[\s.\-]?\d{3}[\s.\-]?\d{4}"                    # telefone
    r")"
)

_H1 = re.compile(r"^# .+", re.MULTILINE)


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


def mask_pii(text: str) -> str:
    """Mascara PII com asteriscos de mesmo tamanho (2ª camada da POC)."""
    return _PII.sub(lambda m: "*" * len(m.group(0)), text)


def _check_sensitive_content(content: str) -> CheckResult:
    found = _PII.findall(content)
    return CheckResult("sensitive_content", not found,
                       "PII detectada no output" if found else "")


def _check_language(content: str) -> CheckResult:
    """Heurística leve: o artefato deve começar num heading H1 (sem preâmbulo)."""
    stripped = content.lstrip()
    ok = bool(_H1.search(content)) and (stripped.startswith("#") or stripped == "")
    return CheckResult("language", ok,
                       "" if ok else "output não inicia em heading Markdown (preâmbulo provável)")


_REGISTRY: dict[str, Callable[[str], CheckResult]] = {
    "sensitive_content": _check_sensitive_content,
    "language": _check_language,
}


def run_check(name: str, content: str) -> CheckResult:
    fn = _REGISTRY.get(name)
    if fn is None:
        return CheckResult(name, True, f"check '{name}' desconhecido — ignorado")
    return fn(content)


def known_checks() -> list[str]:
    return sorted(_REGISTRY)
