"""Tratamento de `sensitive_inputs` (NFR-4, ADR-4).

Segredos (ex.: token) nunca são gravados em artefatos nem logados. Este módulo guarda os
valores e oferece redação para logs. A regra de que segredos não cruzam para o engine é
imposta no `loader` (validação do schema); aqui só guardamos/redigimos.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SecretBag:
    values: dict[str, str] = field(default_factory=dict)

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def redact(self, text: str) -> str:
        """Substitui qualquer valor de segredo presente no texto por ***."""
        out = text
        for v in self.values.values():
            if v:
                out = out.replace(v, "***")
        return out

    def __repr__(self) -> str:  # nunca vazar valores em repr/log
        return f"SecretBag(keys={sorted(self.values)})"
