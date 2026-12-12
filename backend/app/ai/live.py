"""WebSocket bidireccional para voz en tiempo real con Gemini Live API."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import re
from contextlib import suppress
from typing import Any

import google.auth
import websockets
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from google.auth.transport.requests import Request
from pydantic import ValidationError
from starlette.websockets import WebSocketState
from websockets.exceptions import WebSocketException

from app.ai import binding, orders
from app.ai.guard import allowed
from app.ai.history import HISTORY_RULE, HistoryFrame, conversation_history
from app.ai.sessions import (
    append_turn,
    check_rate_limit,
    get_or_create_session,
)
from app.ai.tools import (
    WIEL_SYSTEM_PROMPT,
    ToolSessionContext,
    execute_tool,
    get_gemini_live_tool_declarations,
)
from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai", tags=["ai-voice"])

CLOUD_PLATFORM_SCOPE = ["https://www.googleapis.com/auth/cloud-platform"]
ALLOWED_VOICES: tuple[str, ...] = ("Aoede", "Kore", "Puck", "Charon", "Fenrir", "Zephyr")
DEV_ALLOWED_ORIGINS: frozenset[str] = frozenset(
    {"http://127.0.0.1:3000", "http://localhost:3000"}
)

DEFAULT_VERTEX_LIVE_MODEL = "gemini-3.8-live"
DEFAULT_GEMINI_LIVE_MODEL = "gemini-4-live"
DEFAULT_INPUT_MIME_TYPE = "audio/pcm;rate=16000"
DEFAULT_OUTPUT_MIME_TYPE = "audio/pcm;rate=24000"

MAX_SESSION_ID_LEN = 128
MAX_USER_ID_LEN = 128
MAX_WS_MESSAGE_BYTES = 256 * 1024
MAX_SESSION_BYTES = 64 * 1024 * 1024
MAX_SESSION_CHUNKS = 25_000
UPSTREAM_SETUP_TIMEOUT_SEC = 15.0
UPSTREAM_MAX_FRAME_BYTES = 8 * 1024 * 1024

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9._^-]{1,20}$")


def _is_origin_allowed(origin: str | None, settings: Settings) -> bool:
    if not origin:
        return False
    normalized = origin.strip().rstrip("/")
    if not normalized:
        return False
    allowed = {o.strip().rstrip("/") for o in settings.cors_origins if o.strip()}
    if not os.getenv("K_SERVICE"):
        allowed.update(DEV_ALLOWED_ORIGINS)
    return normalized in allowed


def _get_vertex_access_token() -> str:
    credentials, _ = google.auth.default(scopes=CLOUD_PLATFORM_SCOPE)
    credentials.refresh(Request())
    if not credentials.token:
        raise RuntimeError("Vertex AI ADC access token unavailable")
    return credentials.token


def _resolve_provider_order(settings: Settings, gemini_api_key: str) -> list[str]:
    providers: list[str] = []
    if settings.llm_provider == "vertex":
        if settings.vertex_enabled:
            providers.append("vertex")
        if gemini_api_key:
            providers.append("gemini")
    else:
        if gemini_api_key:
            providers.append("gemini")
        if settings.vertex_enabled:
            providers.append("vertex")
    return providers


def _normalize_live_tools(raw_decls: Any) -> list[dict[str, Any]]:
    if not raw_decls:
        return []
    if isinstance(raw_decls, dict):
        if "functionDeclarations" in raw_decls:
            return [raw_decls]
        return [{"functionDeclarations": [raw_decls]}]
    if isinstance(raw_decls, list):
        if all(isinstance(item, dict) and "functionDeclarations" in item for item in raw_decls):
            return raw_decls
        return [{"functionDeclarations": raw_decls}]
    return []


def _build_system_instruction(
    *,
    selected_symbol: str | None,
    portfolio_authorized: bool,
) -> str:
    parts: list[str] = [
        WIEL_SYSTEM_PROMPT.strip(),
        HISTORY_RULE,
        (
            "MODO VOZ EN TIEMPO REAL:\n"
            "- Hablá en español argentino natural, claro, cercano y profesional (usá voseo: tenés, podés, fijate).\n"
            "- Mantené las respuestas concisas y pensadas para ser escuchadas en voz alta (2 a 4 oraciones salvo que pidan detalle).\n"
            "- Evitá tablas markdown, URLs crudas, bloques de código o listas interminables.\n"
            "- Si el usuario te interrumpe, detenete de inmediato y atendé su nuevo pedido."
        ),
    ]
    ctx_lines = [
        f"- Autorización de portafolio IOL: {'sí' if portfolio_authorized else 'no'}.",
    ]
    if selected_symbol and _SYMBOL_RE.match(selected_symbol.strip()):
        ctx_lines.append(f"- Activo seleccionado en pantalla: {selected_symbol.strip().upper()}.")
    parts.append("CONTEXTO ACTUAL DE LA SESIÓN:\n" + "\n".join(ctx_lines))

    return "\n\n".join(parts)


def _build_setup_payload(
    *,
    model_path: str,
    voice: str,
    system_instruction: str,
    tools_payload: list[dict[str, Any]],
) -> dict[str, Any]:
    setup: dict[str, Any] = {
        "model": model_path,
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": voice,
                    }
                }
            },
        },
        "systemInstruction": {
            "parts": [{"text": system_instruction}],
        },
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},
    }
    if tools_payload:
        setup["tools"] = tools_payload
    return {"setup": setup}


def _build_tool_context(
    *,
    user_id: str,
    session_id: str,
    selected_symbol: str | None,
    portfolio_authorized: bool,
    wiel_user_id: str | None = None,
) -> ToolSessionContext:
    return ToolSessionContext(
        user_id=user_id,
        session_id=session_id,
        selected_symbol=selected_symbol,
        portfolio_authorized=portfolio_authorized,
        wiel_user_id=wiel_user_id,
    )


async def _persist_voice_turn(
    *,
    user_id: str,
    session_id: str,
    input_text: str,
    output_text: str,
    tools_used: list[str] | None = None,
) -> None:
    if input_text:
        await append_turn(
            user_id=user_id,
            session_id=session_id,
            role="user",
            content=input_text,
            modality="voice",
        )
    if output_text:
        await append_turn(
            user_id=user_id,
            session_id=session_id,
            role="assistant",
            content=output_text,
            modality="voice",
            tools_used=tools_used,
        )


async def _open_upstream_ws(
    url: str,
    *,
    headers: dict[str, str] | None = None,
) -> Any:
    connect_kwargs: dict[str, Any] = {
        "max_size": UPSTREAM_MAX_FRAME_BYTES,
        "open_timeout": 10,
        "close_timeout": 5,
    }
    if headers:
        connect_params = inspect.signature(websockets.connect).parameters
        if "additional_headers" in connect_params:
            connect_kwargs["additional_headers"] = headers
        else:
            connect_kwargs["extra_headers"] = headers
    return await websockets.connect(url, **connect_kwargs)


async def _connect_and_setup_upstream(
    *,
    settings: Settings,
    voice: str,
    system_instruction: str,
    tools_payload: list[dict[str, Any]],
) -> tuple[Any, str, str]:
    gemini_api_key = settings.gemini_api_key or os.getenv("GEMINI_API_KEY", "")
    providers = _resolve_provider_order(settings, gemini_api_key)
    if not providers:
        raise RuntimeError("No hay proveedor Gemini Live habilitado.")

    last_error: Exception | None = None
    for provider in providers:
        upstream_ws = None
        try:
            if provider == "vertex":
                token = await asyncio.to_thread(_get_vertex_access_token)
                live_location = (
                    getattr(settings, "vertex_live_location", None)
                    or settings.vertex_location
                    or "global"
                )
                raw_model = (
                    getattr(settings, "vertex_live_model", "")
                    or os.getenv("VERTEX_LIVE_MODEL", DEFAULT_VERTEX_LIVE_MODEL)
                )
                if raw_model.startswith("projects/"):
                    model_path = raw_model
                else:
                    model_id = raw_model.removeprefix("google/")
                    model_path = (
                        f"projects/{settings.gcp_project_id}"
                        f"/locations/{live_location}"
                        f"/publishers/google/models/{model_id}"
                    )
                host = (
                    "aiplatform.googleapis.com"
                    if live_location == "global"
                    else f"{live_location}-aiplatform.googleapis.com"
                )
                url = (
                    f"wss://{host}"
                    "/ws/google.cloud.aiplatform.v1beta1.LlmBidiService/BidiGenerateContent"
                )
                upstream_ws = await _open_upstream_ws(
                    url,
                    headers={"Authorization": f"Bearer {token}"},
                )
            else:
                raw_model = (
                    getattr(settings, "gemini_live_model", "")
                    or os.getenv("GEMINI_LIVE_MODEL", DEFAULT_GEMINI_LIVE_MODEL)
                )
                model_path = (
                    raw_model if raw_model.startswith("models/") else f"models/{raw_model}"
                )
                url = (
                    "wss://generativelanguage.googleapis.com/ws/"
                    "google.ai.generativelanguage.v1beta.GenerativeService."
                    f"BidiGenerateContent?key={gemini_api_key}"
                )
                upstream_ws = await _open_upstream_ws(url)

            setup_msg = _build_setup_payload(
                model_path=model_path,
                voice=voice,
                system_instruction=system_instruction,
                tools_payload=tools_payload,
            )
            await upstream_ws.send(json.dumps(setup_msg))

            raw_ack = await asyncio.wait_for(
                upstream_ws.recv(),
                timeout=UPSTREAM_SETUP_TIMEOUT_SEC,
            )
            ack_text = (
                raw_ack.decode("utf-8") if isinstance(raw_ack, (bytes, bytearray)) else raw_ack
            )
            ack = json.loads(ack_text)
            if "error" in ack:
                raise RuntimeError("Upstream rechazó la configuración inicial.")
            if "setupComplete" not in ack:
                raise RuntimeError("Respuesta inicial inesperada de Gemini Live.")

            display_model = model_path.rsplit("/", 1)[-1]
            logger.info(
                "Sesión Gemini Live conectada provider=%s model=%s voice=%s",
                provider,
                display_model,
                voice,
            )
            return upstream_ws, provider, display_model
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.warning(
                "Fallo conexión upstream Gemini Live provider=%s error=%s",
                provider,
                type(exc).__name__,
            )
            if upstream_ws is not None:
                with suppress(Exception):
                    await upstream_ws.close()

    assert last_error is not None
    raise last_error


async def _send_json_safe(websocket: WebSocket, payload: dict[str, Any]) -> None:
    if websocket.client_state == WebSocketState.CONNECTED:
        await websocket.send_json(payload)


async def _close_client_safe(
    websocket: WebSocket,
    code: int = 1000,
    reason: str = "",
) -> None:
    if websocket.client_state in (WebSocketState.CONNECTING, WebSocketState.CONNECTED):
        with suppress(Exception):
            await websocket.close(code=code, reason=reason)


def _normalize_tool_result(result: Any) -> dict[str, Any]:
    if isinstance(result, dict):
        return result
    if hasattr(result, "model_dump") and callable(result.model_dump):
        dumped = result.model_dump()
        if isinstance(dumped, dict):
            return dumped
        return {"result": dumped}
    return {"result": result}


@router.websocket("/live")
async def gemini_live_voice(
    websocket: WebSocket,
    session_id: str,
    user_id: str = "",
    voice: str = "Aoede",
    selected_symbol: str | None = None,
    portfolio_authorized: bool = False,
) -> None:
    """Proxy WebSocket bidireccional seguro entre el navegador y Gemini Live API."""
    settings = get_settings()

    if not _is_origin_allowed(websocket.headers.get("origin"), settings):
        await _close_client_safe(websocket, code=1008, reason="Origen no autorizado")
        return

    if voice not in ALLOWED_VOICES:
        await _close_client_safe(websocket, code=1008, reason="Voz no permitida")
        return

    clean_session_id = session_id.strip()
    if not clean_session_id or len(clean_session_id) > MAX_SESSION_ID_LEN or not _SESSION_ID_RE.match(clean_session_id):
        await _close_client_safe(websocket, code=1008, reason="session_id inválido")
        return

    clean_user_id = user_id.strip()[:MAX_USER_ID_LEN]

    if not await check_rate_limit(clean_user_id):
        await _close_client_safe(websocket, code=1008, reason="Límite de frecuencia excedido")
        return

    wiel_user_id = binding.lookup(clean_user_id, clean_session_id)
    if wiel_user_id:
        portfolio_authorized = True
    session = await get_or_create_session(
        user_id=clean_user_id,
        session_id=clean_session_id,
        portfolio_authorized=portfolio_authorized,
    )
    await websocket.accept()

    system_instruction = _build_system_instruction(
        selected_symbol=selected_symbol,
        portfolio_authorized=portfolio_authorized,
    )
    tools_payload = _normalize_live_tools(get_gemini_live_tool_declarations())
    tool_ctx = _build_tool_context(
        user_id=clean_user_id,
        session_id=clean_session_id,
        selected_symbol=selected_symbol,
        portfolio_authorized=portfolio_authorized,
        wiel_user_id=wiel_user_id,
    )

    upstream_ws: Any = None
    try:
        upstream_ws, provider, model_name = await _connect_and_setup_upstream(
            settings=settings,
            voice=voice,
            system_instruction=system_instruction,
            tools_payload=tools_payload,
        )
    except Exception:  # noqa: BLE001
        await _send_json_safe(
            websocket,
            {
                "type": "error",
                "code": "upstream_unavailable",
                "detail": (
                    "El servicio de voz Gemini Live no está disponible en este momento. "
                    "Podés continuar usando el chat de texto."
                ),
            },
        )
        await _close_client_safe(websocket, code=1011, reason="Upstream no disponible")
        return

    max_duration_sec = max(10, int(getattr(settings, "ai_voice_max_duration_sec", 600)))
    input_transcript_parts: list[str] = []
    voice_turn = 0  # id del turno de voz, para que el servidor registre el último mensaje real (órdenes simuladas)
    output_transcript_parts: list[str] = []
    turn_tools_used: list[str] = []
    total_client_bytes = 0
    total_client_chunks = 0

    await _send_json_safe(
        websocket,
        {
            "type": "ready",
            "provider": provider,
            "model": model_name,
            "voice": voice,
        },
    )

    async def client_to_upstream() -> None:
        nonlocal total_client_bytes, total_client_chunks
        try:
            while True:
                raw_message = await websocket.receive_text()
                msg_bytes = len(raw_message.encode("utf-8"))
                if msg_bytes > MAX_WS_MESSAGE_BYTES:
                    await _send_json_safe(
                        websocket,
                        {
                            "type": "error",
                            "code": "payload_too_large",
                            "detail": "Mensaje de audio demasiado grande.",
                        },
                    )
                    return

                total_client_bytes += msg_bytes
                total_client_chunks += 1
                if total_client_bytes > MAX_SESSION_BYTES or total_client_chunks > MAX_SESSION_CHUNKS:
                    await _send_json_safe(
                        websocket,
                        {
                            "type": "error",
                            "code": "limit_exceeded",
                            "detail": "Se superó el límite de volumen de la sesión de voz.",
                        },
                    )
                    return

                try:
                    msg = json.loads(raw_message)
                except json.JSONDecodeError:
                    continue

                if not isinstance(msg, dict):
                    continue

                msg_type = msg.get("type")
                if msg_type == "history" and total_client_chunks != 1:
                    await _send_json_safe(websocket, {
                        "type": "error", "code": "invalid_history",
                        "detail": "Solo se admite historial al iniciar la sesión.",
                    })
                    return
                if total_client_chunks == 1 and msg_type != "end":
                    try:
                        frame = HistoryFrame.model_validate(msg) if msg_type == "history" else None
                    except ValidationError:
                        await _send_json_safe(websocket, {
                            "type": "error", "code": "invalid_history",
                            "detail": "El formato del historial no es válido.",
                        })
                        return
                    history = await conversation_history(session, frame.history if frame else None)
                    if history:
                        turns = [
                            {
                                "role": "model" if turn["role"] == "assistant" else "user",
                                "parts": [{"text": turn["content"]}],
                            }
                            for turn in history
                        ]
                        await upstream_ws.send(json.dumps({
                            "clientContent": {"turns": turns, "turnComplete": False},
                        }))
                    if frame is not None:
                        await _send_json_safe(websocket, {"type": "history_ready"})
                        continue
                if msg_type == "audio":
                    data = msg.get("data")
                    if not isinstance(data, str) or not data:
                        continue
                    mime_type = msg.get("mimeType")
                    if not isinstance(mime_type, str) or not mime_type.strip():
                        mime_type = DEFAULT_INPUT_MIME_TYPE
                    await upstream_ws.send(
                        json.dumps(
                            {
                                "realtimeInput": {
                                    "audio": {
                                        "mimeType": mime_type,
                                        "data": data,
                                    }
                                }
                            }
                        )
                    )
                elif msg_type == "activity_start":
                    await upstream_ws.send(json.dumps({"realtimeInput": {"activityStart": {}}}))
                elif msg_type == "activity_end":
                    await upstream_ws.send(json.dumps({"realtimeInput": {"activityEnd": {}}}))
                elif msg_type == "text":
                    text = msg.get("text")
                    if not isinstance(text, str) or not text.strip():
                        continue
                    clean_text = text.strip()
                    if not await allowed(clean_text):
                        await _send_json_safe(websocket, {"type": "notice", "message": "Texto bloqueado por seguridad."})
                        continue
                    input_transcript_parts.append(clean_text)
                    orders.note_user_message(clean_user_id, clean_session_id, clean_text, turn_key=("v", voice_turn))
                    await upstream_ws.send(
                        json.dumps(
                            {
                                "clientContent": {
                                    "turns": [
                                        {
                                            "role": "user",
                                            "parts": [{"text": clean_text}],
                                        }
                                    ],
                                    "turnComplete": True,
                                }
                            }
                        )
                    )
                elif msg_type == "end":
                    return
        except WebSocketDisconnect:
            return

    async def upstream_to_client() -> None:
        try:
            async for raw_frame in upstream_ws:
                frame_text = (
                    raw_frame.decode("utf-8")
                    if isinstance(raw_frame, (bytes, bytearray))
                    else raw_frame
                )
                try:
                    payload = json.loads(frame_text)
                except json.JSONDecodeError:
                    continue
                if not isinstance(payload, dict):
                    continue

                if "error" in payload:
                    await _send_json_safe(
                        websocket,
                        {
                            "type": "error",
                            "code": "upstream_unavailable",
                            "detail": "La sesión de voz con Gemini Live fue interrumpida.",
                        },
                    )
                    return

                server_content = payload.get("serverContent")
                if isinstance(server_content, dict):
                    if server_content.get("interrupted"):
                        await _send_json_safe(websocket, {"type": "interrupted"})

                    model_turn = server_content.get("modelTurn")
                    if isinstance(model_turn, dict):
                        for part in model_turn.get("parts") or ():
                            if not isinstance(part, dict):
                                continue
                            inline_data = part.get("inlineData")
                            if isinstance(inline_data, dict) and inline_data.get("data"):
                                await _send_json_safe(
                                    websocket,
                                    {
                                        "type": "audio",
                                        "data": inline_data["data"],
                                        "mimeType": inline_data.get(
                                            "mimeType", DEFAULT_OUTPUT_MIME_TYPE
                                        ),
                                    },
                                )

                    input_tx = server_content.get("inputTranscription")
                    if isinstance(input_tx, dict) and isinstance(input_tx.get("text"), str):
                        chunk = input_tx["text"]
                        if chunk:
                            input_transcript_parts.append(chunk)
                            orders.note_user_message(
                                clean_user_id, clean_session_id, "".join(input_transcript_parts),
                                turn_key=("v", voice_turn), final=False,
                            )
                            await _send_json_safe(
                                websocket,
                                {
                                    "type": "input_transcript",
                                    "text": "".join(input_transcript_parts).strip(),
                                    "final": False,
                                },
                            )

                    output_tx = server_content.get("outputTranscription")
                    if isinstance(output_tx, dict) and isinstance(output_tx.get("text"), str):
                        chunk = output_tx["text"]
                        if chunk:
                            output_transcript_parts.append(chunk)
                            await _send_json_safe(
                                websocket,
                                {
                                    "type": "output_transcript",
                                    "text": "".join(output_transcript_parts).strip(),
                                    "final": False,
                                },
                            )

                    if server_content.get("turnComplete"):
                        final_input = "".join(input_transcript_parts).strip()
                        final_output = "".join(output_transcript_parts).strip()
                        tools_snapshot = list(turn_tools_used)
                        orders.note_user_message(
                            clean_user_id, clean_session_id, final_input, turn_key=("v", voice_turn), final=True
                        )
                        voice_turn += 1
                        input_transcript_parts.clear()
                        output_transcript_parts.clear()
                        turn_tools_used.clear()
                        if final_input or final_output:
                            with suppress(Exception):
                                if not await allowed(final_input + "\n" + final_output):
                                    raise ValueError("Turno bloqueado")
                                await _persist_voice_turn(
                                    user_id=clean_user_id,
                                    session_id=clean_session_id,
                                    input_text=final_input,
                                    output_text=final_output,
                                    tools_used=tools_snapshot,
                                )
                        await _send_json_safe(
                            websocket,
                            {
                                "type": "turn_complete",
                                "input_transcript": final_input,
                                "output_transcript": final_output,
                            },
                        )

                tool_call = payload.get("toolCall")
                if isinstance(tool_call, dict):
                    function_calls = tool_call.get("functionCalls") or []
                    function_responses: list[dict[str, Any]] = []
                    for fc in function_calls:
                        if not isinstance(fc, dict):
                            continue
                        name = str(fc.get("name") or "")
                        if not name:
                            continue
                        call_id = fc.get("id")
                        raw_args = fc.get("args")
                        if isinstance(raw_args, str):
                            try:
                                raw_args = json.loads(raw_args)
                            except json.JSONDecodeError:
                                raw_args = {}
                        args = raw_args if isinstance(raw_args, dict) else {}

                        await _send_json_safe(websocket, {"type": "tool_call", "name": name})
                        if name not in turn_tools_used:
                            turn_tools_used.append(name)
                        try:
                            if not await allowed("".join(input_transcript_parts).strip()):
                                raise ValueError("Transcripción ausente o bloqueada")
                            orders.note_user_message(
                                clean_user_id, clean_session_id, "".join(input_transcript_parts),
                                turn_key=("v", voice_turn), final=False,
                            )
                            tool_result = await execute_tool(name, args, tool_ctx)
                            response_obj = _normalize_tool_result(tool_result)
                        except Exception:  # noqa: BLE001
                            response_obj = {"error": "No se pudo ejecutar la herramienta."}

                        fn_resp: dict[str, Any] = {
                            "name": name,
                            "response": response_obj,
                        }
                        if call_id:
                            fn_resp["id"] = call_id
                        function_responses.append(fn_resp)

                    if function_responses:
                        await upstream_ws.send(
                            json.dumps(
                                {
                                    "toolResponse": {
                                        "functionResponses": function_responses,
                                    }
                                }
                            )
                        )
        except (WebSocketException, WebSocketDisconnect):
            return

    tasks = [
        asyncio.create_task(client_to_upstream()),
        asyncio.create_task(upstream_to_client()),
    ]
    try:
        done, pending = await asyncio.wait(
            tasks,
            timeout=max_duration_sec,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if not done:
            await _send_json_safe(
                websocket,
                {
                    "type": "error",
                    "code": "session_timeout",
                    "detail": "Se alcanzó el límite máximo de duración de la sesión de voz.",
                },
            )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            with suppress(Exception):
                task.result()
    finally:
        if upstream_ws is not None:
            with suppress(Exception):
                await upstream_ws.close()
        await _close_client_safe(websocket, code=1000)
