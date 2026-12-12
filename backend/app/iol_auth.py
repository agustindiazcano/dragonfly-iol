import os
import time
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import TypeVar
from urllib.parse import parse_qs, urlsplit

import httpx
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken
from pydantic import AnyUrl, BaseModel

IOL_MCP_URL = "https://mcp.invertironline.com"
LOCAL_AUTH = Path(os.environ.get("WIEL_AUTH_DIR", Path(__file__).resolve().parents[1] / ".iol"))
CALLBACK_URL = "http://127.0.0.1:8765/callback"
Model = TypeVar("Model", bound=BaseModel)


class LocalTokenStorage:
    @staticmethod
    def _read(name: str, model: type[Model]) -> Model | None:
        path = LOCAL_AUTH / name
        return model.model_validate_json(path.read_bytes()) if path.is_file() else None

    @staticmethod
    def _write(name: str, value: BaseModel) -> None:
        LOCAL_AUTH.mkdir(mode=0o700, exist_ok=True)
        path = LOCAL_AUTH / name
        temp = path.with_suffix(".tmp")
        temp.write_text(value.model_dump_json(), encoding="utf-8")
        temp.replace(path)

    async def get_tokens(self) -> OAuthToken | None:
        return self._read("tokens.json", OAuthToken)

    async def renew(self, force: bool = False) -> OAuthToken | None:
        """Renovar antes del vencimiento bajo el lock de conexión del backend."""
        tokens = await self.get_tokens()
        if not tokens:
            return None
        issued = (LOCAL_AUTH / "tokens.json").stat().st_mtime
        if not force and (not tokens.expires_in or time.time() < issued + tokens.expires_in - 75):
            return tokens
        info = await self.get_client_info()
        if not info or not tokens.refresh_token:
            return None
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(IOL_MCP_URL + "/token", data={
                "grant_type": "refresh_token",
                "client_id": info.client_id,
                "refresh_token": tokens.refresh_token,
            })
        if response.status_code in (400, 401, 403):
            return None
        response.raise_for_status()
        data = response.json()
        if not data.get("refresh_token"):
            data["refresh_token"] = tokens.refresh_token
        updated = OAuthToken.model_validate(data)
        await self.set_tokens(updated)
        return updated

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self._write("tokens.json", tokens)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self._read("client.json", OAuthClientInformationFull)

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._write("client.json", client_info)


def iol_oauth(storage: LocalTokenStorage, redirect_handler=None, callback_handler=None):
    return OAuthClientProvider(
        server_url=IOL_MCP_URL,
        client_metadata=OAuthClientMetadata(
            client_name="Wiel",
            redirect_uris=[AnyUrl(CALLBACK_URL)],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
        ),
        storage=storage,
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
    )


async def authorize(redirect_url: asyncio.Future[str] | None = None) -> None:
    callback: dict[str, list[str]] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlsplit(self.path)
            if url.path != "/callback":
                self.send_error(404)
                return
            callback.update(parse_qs(url.query))
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write("Volvé a Wiel y pulsá Actualizar para verificar la vinculación.".encode())

        def log_message(self, format: str, *args: object) -> None:
            pass  # La URL de retorno incluye el código de autorización.

    with HTTPServer(("127.0.0.1", 8765), Handler) as server:
        server.timeout = 300

        async def redirect(url: str) -> None:
            if redirect_url is None:
                print("Abrí este enlace y elegí Solo lectura en IOL:", url, sep="\n", flush=True)
            elif not redirect_url.done():
                redirect_url.set_result(url)

        async def receive() -> tuple[str, str | None]:
            await asyncio.to_thread(server.handle_request)
            if "code" not in callback:
                raise ValueError("IOL no devolvió un código de autorización.")
            return callback["code"][0], callback.get("state", [None])[0]

        auth = iol_oauth(LocalTokenStorage(), redirect, receive)
        async with httpx.AsyncClient(auth=auth) as client:
            async with streamable_http_client(IOL_MCP_URL, http_client=client) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
    print("Cuenta IOL vinculada.")


if __name__ == "__main__":
    try:
        asyncio.run(authorize())
    except Exception:
        raise SystemExit("No se pudo vincular IOL. Revisá el consentimiento e intentá de nuevo.") from None
