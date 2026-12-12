from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Literal
from weakref import WeakKeyDictionary

from pydantic import BaseModel, Field

from app.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_MAX_TURNS_PER_SESSION = 40
DEFAULT_MAX_MESSAGE_CHARS = 4000
DEFAULT_SESSION_TTL_SECONDS = 1800
DEFAULT_RATE_LIMIT_PER_MINUTE = 20


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_ai_limits() -> dict[str, int]:
    """Return active AI guardrail limits with safe defaults."""
    settings = get_settings()
    return {
        "ai_max_turns_per_session": max(
            1, int(getattr(settings, "ai_max_turns_per_session", DEFAULT_MAX_TURNS_PER_SESSION))
        ),
        "ai_max_message_chars": max(
            1, int(getattr(settings, "ai_max_message_chars", DEFAULT_MAX_MESSAGE_CHARS))
        ),
        "ai_session_ttl_seconds": max(
            1, int(getattr(settings, "ai_session_ttl_seconds", DEFAULT_SESSION_TTL_SECONDS))
        ),
        "ai_rate_limit_per_minute": max(
            1, int(getattr(settings, "ai_rate_limit_per_minute", DEFAULT_RATE_LIMIT_PER_MINUTE))
        ),
    }


class ChatTurn(BaseModel):
    """Single conversational turn shared between text chat and voice modalities."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    role: Literal["user", "assistant"]
    content: str
    modality: Literal["text", "voice"] = "text"
    created_at: str = Field(default_factory=_utc_now_iso)
    tools_used: list[str] = Field(default_factory=list)


class SessionRecord(BaseModel):
    """In-memory session state strictly isolated per (user_id, session_id)."""

    user_id: str
    session_id: str
    created_at: str = Field(default_factory=_utc_now_iso)
    updated_at: str = Field(default_factory=_utc_now_iso)
    messages: list[ChatTurn] = Field(default_factory=list)
    turn_count: int = 0
    total_chars: int = 0
    voice_seconds_used: float = 0.0
    portfolio_authorized: bool = False


_sessions: dict[tuple[str, str], SessionRecord] = {}
_session_last_active: dict[tuple[str, str], float] = {}
_rate_limit_buckets: dict[str, list[float]] = {}
_loop_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def _get_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _loop_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _loop_locks[loop] = lock
    return lock


def _purge_expired_locked(now_mono: float, ttl_seconds: int) -> int:
    expired_keys = [
        key
        for key, last_active in _session_last_active.items()
        if (now_mono - last_active) >= ttl_seconds
    ]
    for key in expired_keys:
        _sessions.pop(key, None)
        _session_last_active.pop(key, None)

    cutoff_rate = now_mono - 60.0
    stale_users: list[str] = []
    for uid, timestamps in _rate_limit_buckets.items():
        recent = [ts for ts in timestamps if ts > cutoff_rate]
        if recent:
            _rate_limit_buckets[uid] = recent
        else:
            stale_users.append(uid)
    for uid in stale_users:
        _rate_limit_buckets.pop(uid, None)

    if expired_keys:
        logger.debug("Purged %d expired AI session(s)", len(expired_keys))
    return len(expired_keys)


async def cleanup_expired_sessions() -> int:
    """Explicitly purge expired sessions and stale rate-limit windows."""
    limits = get_ai_limits()
    async with _get_lock():
        return _purge_expired_locked(time.monotonic(), limits["ai_session_ttl_seconds"])


async def get_or_create_session(
    user_id: str,
    session_id: str,
    *,
    portfolio_authorized: bool | None = None,
) -> SessionRecord:
    """Fetch an active session or create a new one, isolated by (user_id, session_id)."""
    limits = get_ai_limits()
    key = (user_id, session_id)
    now_mono = time.monotonic()

    async with _get_lock():
        _purge_expired_locked(now_mono, limits["ai_session_ttl_seconds"])
        record = _sessions.get(key)
        if record is None:
            now_iso = _utc_now_iso()
            record = SessionRecord(
                user_id=user_id,
                session_id=session_id,
                created_at=now_iso,
                updated_at=now_iso,
                portfolio_authorized=bool(portfolio_authorized) if portfolio_authorized is not None else False,
            )
            _sessions[key] = record
        elif portfolio_authorized is not None:
            record.portfolio_authorized = portfolio_authorized
            record.updated_at = _utc_now_iso()

        _session_last_active[key] = now_mono
        return record.model_copy(deep=True)


async def get_session(user_id: str, session_id: str) -> SessionRecord | None:
    """Return an existing non-expired session without creating one."""
    limits = get_ai_limits()
    key = (user_id, session_id)
    now_mono = time.monotonic()

    async with _get_lock():
        _purge_expired_locked(now_mono, limits["ai_session_ttl_seconds"])
        record = _sessions.get(key)
        if record is None:
            return None
        _session_last_active[key] = now_mono
        return record.model_copy(deep=True)


async def append_turn(
    user_id: str,
    session_id: str,
    role: Literal["user", "assistant"],
    content: str,
    modality: Literal["text", "voice"] = "text",
    tools_used: list[str] | None = None,
    turn_id: str | None = None,
    voice_seconds_delta: float = 0.0,
    portfolio_authorized: bool | None = None,
) -> ChatTurn:
    """Append a text or voice turn to the isolated (user_id, session_id) session."""
    limits = get_ai_limits()
    key = (user_id, session_id)
    now_mono = time.monotonic()
    now_iso = _utc_now_iso()

    async with _get_lock():
        _purge_expired_locked(now_mono, limits["ai_session_ttl_seconds"])
        record = _sessions.get(key)
        if record is None:
            record = SessionRecord(
                user_id=user_id,
                session_id=session_id,
                created_at=now_iso,
                updated_at=now_iso,
                portfolio_authorized=bool(portfolio_authorized) if portfolio_authorized is not None else False,
            )
            _sessions[key] = record
        elif portfolio_authorized is not None:
            record.portfolio_authorized = portfolio_authorized

        turn = ChatTurn(
            id=turn_id or uuid.uuid4().hex,
            role=role,
            content=content,
            modality=modality,
            created_at=now_iso,
            tools_used=list(tools_used) if tools_used else [],
        )
        record.messages.append(turn)
        record.turn_count += 1
        record.total_chars += len(content)
        if voice_seconds_delta > 0:
            record.voice_seconds_used += voice_seconds_delta
        record.updated_at = now_iso
        _session_last_active[key] = now_mono
        return turn.model_copy(deep=True)


async def get_history_messages(
    user_id: str,
    session_id: str,
    limit: int = 20,
) -> list[dict[str, str]]:
    """Return the most recent conversation turns formatted as OpenAI-compatible messages."""
    if limit <= 0:
        return []
    limits = get_ai_limits()
    key = (user_id, session_id)
    now_mono = time.monotonic()

    async with _get_lock():
        _purge_expired_locked(now_mono, limits["ai_session_ttl_seconds"])
        record = _sessions.get(key)
        if record is None:
            return []
        _session_last_active[key] = now_mono
        recent_turns = record.messages[-limit:]
        return [{"role": turn.role, "content": turn.content} for turn in recent_turns]


async def delete_session(user_id: str, session_id: str) -> bool:
    """Delete a session for (user_id, session_id). Returns True if it existed."""
    limits = get_ai_limits()
    key = (user_id, session_id)
    now_mono = time.monotonic()

    async with _get_lock():
        _purge_expired_locked(now_mono, limits["ai_session_ttl_seconds"])
        existed = key in _sessions
        _sessions.pop(key, None)
        _session_last_active.pop(key, None)
        return existed


async def check_rate_limit(user_id: str) -> bool:
    """Check and record a request against the per-minute sliding-window limit for user_id."""
    limits = get_ai_limits()
    max_per_min = limits["ai_rate_limit_per_minute"]
    now_mono = time.monotonic()
    cutoff = now_mono - 60.0

    async with _get_lock():
        timestamps = [ts for ts in _rate_limit_buckets.get(user_id, []) if ts > cutoff]
        if len(timestamps) >= max_per_min:
            _rate_limit_buckets[user_id] = timestamps
            return False
        timestamps.append(now_mono)
        _rate_limit_buckets[user_id] = timestamps
        return True
