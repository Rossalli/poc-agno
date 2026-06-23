"""AuthN do engine (M4) + domínio de chaves corporativas.

No MVP, se `SDD_ENGINE_TOKEN` estiver definido, exige `Authorization: Bearer <token>`. As
chaves corporativas dos providers são variáveis de ambiente do host do engine (não vêm do dev).
"""

from __future__ import annotations

import os

from fastapi import Header, HTTPException


def require_auth(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("SDD_ENGINE_TOKEN")
    if not expected:
        return  # auth desligada no MVP local
    if authorization != f"Bearer {expected}":
        raise HTTPException(401, "engine: token inválido")
