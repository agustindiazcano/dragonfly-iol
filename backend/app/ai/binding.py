"""Asocia cada sesión de chat o voz con el usuario de Wiel que la abrió (para usar su cuenta de IOL)."""
from __future__ import annotations

import time

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.auth import CurrentUser

router = APIRouter(prefix="/api/ai")
TTL_SECONDS = 12 * 3600
_bindings: dict[tuple[str, str], tuple[str, float]] = {}


class BindBody(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)


def lookup(user_id: str, session_id: str) -> str | None:
    entry = _bindings.get((user_id, session_id))
    if not entry:
        return None
    if entry[1] < time.time():
        _bindings.pop((user_id, session_id), None)
        return None
    return entry[0]


@router.post("/bind", status_code=204)
def bind(body: BindBody, user: CurrentUser) -> None:
    now = time.time()
    if len(_bindings) > 5000:
        for key in [k for k, v in _bindings.items() if v[1] < now]:
            _bindings.pop(key, None)
    _bindings[(body.user_id, body.session_id)] = (user.id, now + TTL_SECONDS)
