"""Autenticación OAuth2 para la API REST v2 de InvertirOnline."""

import asyncio
import re
from time import monotonic

import httpx
from pydantic import BaseModel, ConfigDict, PositiveInt, SecretStr, ValidationError

_SANDBOX_URL = "https://api-sandbox.invertironline.com"
_LIVE_URL = "https://api.invertironline.com"
_BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")


class IOLAuthError(Exception):
    """Error de autenticación sin credenciales ni contenido de la respuesta."""


class _RefreshRejected(IOLAuthError):
    pass


class _TokenResponse(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: SecretStr
    refresh_token: SecretStr
    expires_in: PositiveInt
    token_type: str


class IOLAuth:
    """Obtiene y renueva un token por instancia y bucle de eventos."""

    def __init__(self, username: str, password: str, *, sandbox: bool = True) -> None:
        if not username.strip() or not password:
            raise IOLAuthError("Faltan las credenciales de IOL.")
        self._username = SecretStr(username)
        self._password = SecretStr(password)
        self._base_url = _LIVE_URL if sandbox is False else _SANDBOX_URL
        self._lock = asyncio.Lock()
        self._tokens: _TokenResponse | None = None
        self._expires_at = 0.0
        self._refresh_at = 0.0

    @property
    def base_url(self) -> str:
        """Origen de IOL para el que se emite el token."""
        return self._base_url

    async def authorization_headers(self) -> dict[str, str]:
        """Devuelve el encabezado Bearer, renovándolo cuando corresponda."""
        async with self._lock:
            if self._tokens is None or monotonic() >= self._refresh_at:
                await self._renew()
            if self._tokens is None or monotonic() >= self._expires_at:
                raise IOLAuthError("El token de IOL venció antes de poder utilizarlo.")
            access_token = self._tokens.access_token.get_secret_value()
            return {"Authorization": f"Bearer {access_token}"}

    async def _renew(self) -> None:
        async with httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            if self._tokens is not None:
                try:
                    await self._request_token(
                        client,
                        {
                            "grant_type": "refresh_token",
                            "refresh_token": self._tokens.refresh_token.get_secret_value(),
                        },
                    )
                    return
                except _RefreshRejected:
                    self._tokens = None

            await self._request_token(
                client,
                {
                    "grant_type": "password",
                    "username": self._username.get_secret_value(),
                    "password": self._password.get_secret_value(),
                },
            )

    async def _request_token(
        self, client: httpx.AsyncClient, form: dict[str, str]
    ) -> None:
        requested_at = monotonic()
        try:
            response = await client.post(f"{self.base_url}/token", data=form)
        except httpx.RequestError:
            raise IOLAuthError("No se pudo contactar al servicio de IOL.") from None

        if form["grant_type"] == "refresh_token" and (
            response.status_code == 401
            or (response.status_code == 400 and _is_invalid_grant(response))
        ):
            raise _RefreshRejected("IOL rechazó la renovación del token.")
        if not response.is_success:
            raise IOLAuthError(f"IOL rechazó la autenticación (HTTP {response.status_code}).")

        try:
            tokens = _TokenResponse.model_validate_json(response.content)
        except ValidationError:
            raise IOLAuthError("IOL devolvió una respuesta de autenticación inválida.") from None

        if (
            tokens.token_type.lower() != "bearer"
            or not _BEARER_TOKEN.fullmatch(tokens.access_token.get_secret_value())
            or not tokens.refresh_token.get_secret_value().strip()
        ):
            raise IOLAuthError("IOL devolvió tokens inválidos.")

        self._tokens = tokens
        self._expires_at = requested_at + tokens.expires_in
        self._refresh_at = self._expires_at - min(30, tokens.expires_in / 10)


def _is_invalid_grant(response: httpx.Response) -> bool:
    try:
        payload = response.json()
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("error") == "invalid_grant"
