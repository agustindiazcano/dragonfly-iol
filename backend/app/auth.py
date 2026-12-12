"""Registro, login y estado persistido por usuario (email + contraseña, JWT)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Annotated, Any, Literal

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import get_connection

log = logging.getLogger("wiel.auth")
router = APIRouter(prefix="/api")

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
SCHEMA = Path(__file__).with_name("users.sql")  # dentro de app/: el Dockerfile solo copia app/
MAX_STATE_BYTES = 256 * 1024
ISSUER = "wiel"
RENEW_AFTER_SECONDS = 24 * 3600

_dev_secret = secrets.token_urlsafe(48)
_attempts: dict[str, list[float]] = {}
_schema_ready = False


def ensure_schema() -> None:
    global _schema_ready
    if _schema_ready:
        return
    with get_connection() as conn:
        conn.execute(SCHEMA.read_text(encoding="utf8"))
    _schema_ready = True


def _secret() -> str:
    configured = get_settings().jwt_secret
    if configured:
        return configured
    if os.getenv("K_SERVICE"):
        raise HTTPException(503, "La autenticación no está configurada en el servidor.")
    return _dev_secret


def _hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32
        )
        return hmac.compare_digest(candidate, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = _hash("dummy-password-for-timing")


def _token(user_id: str, email: str) -> str:
    now = int(time.time())
    ttl = get_settings().jwt_ttl_days * 86400
    payload = {"sub": user_id, "email": email, "iss": ISSUER, "iat": now, "exp": now + ttl}
    return jwt.encode(payload, _secret(), algorithm="HS256")


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=200)


class AuthUser(BaseModel):
    id: str
    email: str
    iat: int = Field(default=0, exclude=True)


class AuthResponse(BaseModel):
    token: str
    user: AuthUser


def _clean_email(raw: str) -> str:
    email = raw.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Ingresá un email válido.")
    return email


def _attempt_key(request: Request, email: str) -> str:
    ip = request.client.host if request.client else "?"
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return f"{forwarded or ip}|{email}"


def _throttle(request: Request, email: str) -> None:
    now = time.monotonic()
    key = _attempt_key(request, email)
    recent = [t for t in _attempts.get(key, []) if now - t < 900]
    if len(recent) >= 10:
        raise HTTPException(429, "Demasiados intentos. Probá de nuevo en unos minutos.")
    recent.append(now)
    _attempts[key] = recent
    if len(_attempts) > 5000:
        for stale in [k for k, v in _attempts.items() if not v or now - v[-1] > 900]:
            _attempts.pop(stale, None)


def _db_error(exc: Exception) -> HTTPException:
    log.warning("Fallo de base de datos en auth: %s", exc)
    return HTTPException(503, "El servicio de cuentas no está disponible. Probá más tarde.")


@router.post("/auth/register", response_model=AuthResponse, status_code=201)
def register(body: Credentials, request: Request) -> AuthResponse:
    email = _clean_email(body.email)
    if len(body.password) < 10:
        raise HTTPException(400, "La contraseña debe tener al menos 10 caracteres.")
    _throttle(request, email)
    try:
        ensure_schema()
        with get_connection() as conn:
            row = conn.execute(
                "INSERT INTO users (email, password_hash, last_login_at) "
                "VALUES (%s, %s, now()) ON CONFLICT (email) DO NOTHING RETURNING id",
                (email, _hash(body.password)),
            ).fetchone()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc
    if not row:
        raise HTTPException(409, "Ya existe una cuenta con ese email.")
    uid = str(row[0])
    return AuthResponse(token=_token(uid, email), user=AuthUser(id=uid, email=email))


@router.post("/auth/login", response_model=AuthResponse)
def login(body: Credentials, request: Request) -> AuthResponse:
    email = _clean_email(body.email)
    _throttle(request, email)
    try:
        ensure_schema()
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id, password_hash FROM users WHERE email = %s", (email,)
            ).fetchone()
            ok = _verify(body.password, row[1] if row else _DUMMY_HASH)
            if not row or not ok:
                raise HTTPException(401, "Email o contraseña incorrectos.")
            conn.execute("UPDATE users SET last_login_at = now() WHERE id = %s", (row[0],))
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc
    uid = str(row[0])
    _attempts.pop(_attempt_key(request, email), None)
    return AuthResponse(token=_token(uid, email), user=AuthUser(id=uid, email=email))


def current_user(authorization: Annotated[str | None, Header()] = None) -> AuthUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Iniciá sesión para continuar.")
    try:
        claims = jwt.decode(
            authorization[7:].strip(), _secret(), algorithms=["HS256"], issuer=ISSUER,
            options={"require": ["exp", "sub", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "La sesión venció. Iniciá sesión de nuevo.") from exc
    return AuthUser(id=str(claims["sub"]), email=str(claims.get("email", "")), iat=int(claims["iat"]))


CurrentUser = Annotated[AuthUser, Depends(current_user)]


@router.get("/auth/me")
def me(user: CurrentUser) -> dict[str, Any]:
    """Valida la sesión y renueva el token si tiene más de un día."""
    try:
        with get_connection() as conn:
            exists = conn.execute("SELECT 1 FROM users WHERE id = %s", (user.id,)).fetchone()
    except Exception as exc:
        raise _db_error(exc) from exc
    if not exists:
        raise HTTPException(401, "La cuenta ya no existe.")
    out: dict[str, Any] = {"user": user.model_dump()}
    if time.time() - user.iat > RENEW_AFTER_SECONDS:
        out["token"] = _token(user.id, user.email)
    return out


class DeleteAccount(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/auth/delete-account", status_code=204)
def delete_account(body: DeleteAccount, user: CurrentUser) -> None:
    """Borra la cuenta y todo su estado guardado (ON DELETE CASCADE)."""
    try:
        with get_connection() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user.id,)).fetchone()
            if not row or not _verify(body.password, row[0]):
                raise HTTPException(401, "Contraseña incorrecta.")
            conn.execute("DELETE FROM users WHERE id = %s", (user.id,))
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc


StateKey = Literal["bot", "strategy", "preferences"]


class StateBody(BaseModel):
    value: dict[str, Any]


@router.get("/user/state")
def get_state(user: CurrentUser) -> dict[str, Any]:
    try:
        ensure_schema()
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT key, value, updated_at FROM user_state WHERE user_id = %s", (user.id,)
            ).fetchall()
    except Exception as exc:
        raise _db_error(exc) from exc
    return {k: {"value": v, "updatedAt": t.isoformat()} for k, v, t in rows}


@router.put("/user/state/{key}")
def put_state(key: StateKey, body: StateBody, user: CurrentUser) -> dict[str, Any]:
    raw = json.dumps(body.value, allow_nan=False)
    if len(raw.encode()) > MAX_STATE_BYTES:
        raise HTTPException(413, "El estado es demasiado grande.")
    try:
        ensure_schema()
        with get_connection() as conn:
            row = conn.execute(
                "INSERT INTO user_state (user_id, key, value) VALUES (%s, %s, %s::jsonb) "
                "ON CONFLICT (user_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now() "
                "RETURNING updated_at",
                (user.id, key, raw),
            ).fetchone()
    except Exception as exc:
        raise _db_error(exc) from exc
    return {"updatedAt": row[0].isoformat()}


@router.delete("/user/state/{key}", status_code=204)
def delete_state(key: StateKey, user: CurrentUser) -> None:
    try:
        with get_connection() as conn:
            conn.execute("DELETE FROM user_state WHERE user_id = %s AND key = %s", (user.id, key))
    except Exception as exc:
        raise _db_error(exc) from exc
