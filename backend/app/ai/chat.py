from __future__ import annotations

import asyncio
import dataclasses
import inspect
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.ai import binding, guard
from app.ai.history import HISTORY_RULE, BrowserHistory, conversation_history
from app.ai.library import search_help
from app.ai.sessions import (
    SessionRecord,
    append_turn,
    check_rate_limit,
    delete_session,
    get_ai_limits,
    get_or_create_session,
    get_session,
)
from app.ai.tools import (
    WIEL_SYSTEM_PROMPT,
    ToolSessionContext,
    execute_tool,
    get_openai_tool_declarations,
)
from app.config import ModelTier, get_settings
from app.llm.vertex import (
    _get_gemini_client,
    _get_vertex_client,
    get_llm_config_summary,
    resolve_model,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai", tags=["ai"])

SUPPORTED_VOICES: list[str] = ["Aoede", "Kore", "Puck", "Charon", "Fenrir", "Zephyr"]
MAX_TOOL_ROUNDS = 4

_USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_SENSITIVE_KEYS = frozenset(
    {
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "password",
        "secret",
        "authorization",
        "credentials",
        "positions",
        "balances",
        "total_valuation",
    }
)
_CHUNK_SENTINEL = object()


class ChatRequest(BaseModel):
    message: str
    history: BrowserHistory | None = None
    session_id: str
    tier: ModelTier = "flash"
    local_request: bool = False
    selected_symbol: str | None = None
    portfolio_authorized: bool = False
    frontend_context: dict[str, Any] | None = None


def _validate_session_id(session_id: str) -> str:
    cleaned = session_id.strip()
    if not _SESSION_ID_RE.fullmatch(cleaned):
        raise HTTPException(status_code=400, detail="session_id inválido.")
    return cleaned


def _resolve_user_id(request: Request, session_id: str) -> str:
    raw = request.headers.get("X-Wiel-User-Id")
    if raw is None or not raw.strip():
        return f"anon-{session_id}"
    cleaned = raw.strip()
    if not _USER_ID_RE.fullmatch(cleaned):
        raise HTTPException(status_code=400, detail="Header X-Wiel-User-Id inválido.")
    return cleaned


def _select_providers() -> list[str]:
    settings = get_settings()
    providers: list[str] = []
    if settings.llm_provider == "vertex":
        if settings.vertex_enabled:
            providers.append("vertex")
        if settings.gemini_api_key:
            providers.append("gemini")
    else:
        if settings.gemini_api_key:
            providers.append("gemini")
        if settings.vertex_enabled:
            providers.append("vertex")
    return providers


def _get_client_for_provider(provider: str) -> Any:
    if provider == "vertex":
        return _get_vertex_client()
    return _get_gemini_client()


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sanitize_frontend_context(frontend_context: dict[str, Any] | None) -> dict[str, Any] | None:
    if not frontend_context:
        return None
    quotes = []
    rows = frontend_context.get("quotes_snapshot", [])
    if not isinstance(rows, list):
        return None
    for row in [frontend_context.get("selected_asset"), *rows[:12]]:
        if not isinstance(row, dict) or row.get("source") == "Demo":
            continue
        symbol, price = row.get("symbol"), row.get("price")
        if not isinstance(symbol, str) or not re.fullmatch(r"[A-Za-z0-9._$-]{1,24}", symbol):
            continue
        if type(price) in (int, float) and 0 < price < 1e15 and row.get("currency") in ("ARS", "USD"):
            quotes.append({"symbol": symbol, "price": price, "currency": row["currency"]})
    return {"quotes": quotes} if quotes else None


def _build_system_messages(body: ChatRequest) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": WIEL_SYSTEM_PROMPT}]
    context_parts: list[str] = []
    if body.selected_symbol:
        context_parts.append(f"selected_symbol={body.selected_symbol.strip()[:32]}")
    context_parts.append(f"portfolio_authorized={str(body.portfolio_authorized).lower()}")
    if context_parts:
        messages.append(
            {
                "role": "system",
                "content": "Contexto de sesión actual: " + " | ".join(context_parts),
            }
        )
    return messages


def _build_tool_context(
    *,
    user_id: str,
    session_id: str,
    selected_symbol: str | None,
    portfolio_authorized: bool,
    frontend_context: dict[str, Any] | None,
    wiel_user_id: str | None = None,
) -> ToolSessionContext:
    candidates: dict[str, Any] = {
        "user_id": user_id,
        "session_id": session_id,
        "selected_symbol": selected_symbol,
        "portfolio_authorized": portfolio_authorized,
        "frontend_context": frontend_context,
        "wiel_user_id": wiel_user_id,
    }
    accepted: set[str] | None = None
    model_fields = getattr(ToolSessionContext, "model_fields", None)
    if isinstance(model_fields, dict):
        accepted = set(model_fields.keys())
    elif dataclasses.is_dataclass(ToolSessionContext):
        accepted = {f.name for f in dataclasses.fields(ToolSessionContext)}
    else:
        try:
            sig = inspect.signature(ToolSessionContext)
            if not any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            ):
                accepted = set(sig.parameters.keys())
        except (TypeError, ValueError):
            accepted = None

    filtered = (
        {k: v for k, v in candidates.items() if k in accepted}
        if accepted is not None
        else candidates
    )
    return ToolSessionContext(**filtered)


async def _invoke_execute_tool(
    tool_name: str,
    arguments: dict[str, Any],
    tool_ctx: ToolSessionContext,
) -> Any:
    try:
        sig = inspect.signature(execute_tool)
        params = list(sig.parameters.values())
        if len(params) >= 3:
            res = execute_tool(tool_name, arguments, tool_ctx)
        elif len(params) == 2:
            res = execute_tool(tool_name, arguments)
        else:
            res = execute_tool(tool_name)
    except TypeError:
        res = execute_tool(tool_name, arguments, tool_ctx)

    if inspect.isawaitable(res):
        return await res
    return res


def _summarize_tool_result(
    call_id: str,
    tool_name: str,
    raw_result: Any,
) -> tuple[str, dict[str, Any]]:
    status = "ok"
    summary_text = "Herramienta ejecutada."
    llm_payload_str: str

    if isinstance(raw_result, BaseModel):
        data = raw_result.model_dump()
        llm_payload_str = json.dumps(data, ensure_ascii=False, default=str)
    elif isinstance(raw_result, dict):
        data = raw_result
        llm_payload_str = json.dumps(data, ensure_ascii=False, default=str)
    elif isinstance(raw_result, str):
        llm_payload_str = raw_result
        try:
            parsed = json.loads(raw_result)
            data = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            data = {}
            if raw_result.strip():
                summary_text = raw_result.strip()[:200]
    else:
        data = {}
        llm_payload_str = json.dumps({"result": str(raw_result)}, ensure_ascii=False)

    if data:
        raw_status = str(data.get("status", "")).lower()
        if (
            data.get("ok") is False
            or data.get("error")
            or raw_status in {"error", "unavailable", "unauthorized", "invalid_arguments"}
        ):
            status = "error"
        for key in ("summary", "message", "reason", "error", "status"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                summary_text = val.strip()[:200]
                break
        else:
            safe_keys = [
                f"{k}={v}"
                for k, v in data.items()
                if str(k).lower() not in _SENSITIVE_KEYS
                and isinstance(v, (str, int, float, bool))
            ]
            if safe_keys:
                summary_text = ", ".join(safe_keys[:4])[:200]

    sse_payload = {
        "id": call_id,
        "name": tool_name,
        "status": status,
        "summary": summary_text,
    }
    return llm_payload_str, sse_payload


def _open_completion_stream(
    client: Any,
    kwargs: dict[str, Any],
    timeout_s: float,
) -> Any:
    return client.chat.completions.create(**kwargs, stream=True, timeout=timeout_s)


def _next_chunk(stream_iter: Any) -> Any:
    return next(stream_iter, _CHUNK_SENTINEL)


def _close_stream(stream: Any) -> None:
    close_fn = getattr(stream, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:  # noqa: BLE001
            logger.debug("No se pudo cerrar el stream de chat.")


def _sanitize_tool_args_for_sse(args: dict[str, Any]) -> dict[str, Any]:
    return {
        k: ("[redacted]" if str(k).lower() in _SENSITIVE_KEYS else v)
        for k, v in args.items()
    }


@router.post("/chat")
async def chat_stream(body: ChatRequest, request: Request) -> StreamingResponse:
    session_id = _validate_session_id(body.session_id)
    user_id = _resolve_user_id(request, session_id)
    # Si el usuario conectó su cuenta de IOL en Wiel, el agente puede consultarla.
    wiel_user_id = binding.lookup(user_id, session_id)
    if wiel_user_id:
        body.portfolio_authorized = True

    user_message = body.message.strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="El mensaje no puede estar vacío.")

    limits = get_ai_limits()
    if len(body.message) > limits["ai_max_message_chars"]:
        raise HTTPException(
            status_code=400,
            detail=f"El mensaje supera el límite de {limits['ai_max_message_chars']} caracteres.",
        )

    if not await check_rate_limit(user_id):
        raise HTTPException(
            status_code=429,
            detail="Se superó el límite de solicitudes por minuto. Esperá unos segundos.",
        )

    if body.selected_symbol and not re.fullmatch(r"[A-Za-z0-9._$-]{1,24}", body.selected_symbol):
        raise HTTPException(400, "Símbolo inválido.")
    try:
        safe = await guard.allowed(user_message)
    except RuntimeError:
        raise HTTPException(503, "No se pudo validar el mensaje. Intentá nuevamente.") from None
    if not safe:
        raise HTTPException(403, "Mensaje bloqueado por seguridad. Reformulá tu consulta.")
    # El servidor registra el último mensaje real del usuario: es lo que valida confirm_order («confirmar»).
    from app.ai import orders as _orders

    _orders.note_user_message(user_id, session_id, user_message)
    if body.local_request:
        # El navegador conserva los importes privados y valida la propuesta al confirmar.
        return StreamingResponse(iter([_sse_event("done", {"local_checked": True})]),
                                 media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    session = await get_or_create_session(
        user_id,
        session_id,
        portfolio_authorized=body.portfolio_authorized,
    )
    if session.turn_count >= limits["ai_max_turns_per_session"]:
        raise HTTPException(
            status_code=429,
            detail="Se alcanzó el máximo de turnos para esta sesión. Iniciá una nueva conversación.",
        )

    providers = _select_providers()
    if not providers:
        raise HTTPException(status_code=503, detail="No hay proveedores LLM habilitados.")

    history = await conversation_history(session, body.history)
    await append_turn(
        user_id,
        session_id,
        role="user",
        content=user_message,
        modality="text",
        portfolio_authorized=body.portfolio_authorized,
    )

    llm_messages: list[dict[str, Any]] = _build_system_messages(body)
    if history:
        llm_messages.append({"role": "system", "content": HISTORY_RULE})
    llm_messages.extend(history)
    llm_messages.append({"role": "user", "content": user_message})

    tool_declarations = get_openai_tool_declarations()
    tool_ctx = _build_tool_context(
        user_id=user_id,
        session_id=session_id,
        selected_symbol=body.selected_symbol,
        portfolio_authorized=body.portfolio_authorized,
        frontend_context=_sanitize_frontend_context(body.frontend_context),
        wiel_user_id=wiel_user_id,
    )

    settings = get_settings()
    timeout_s = (
        settings.llm_fast_timeout_ms / 1000.0
        if body.tier in ("hydrogen", "fast")
        else settings.llm_default_timeout_ms / 1000.0
    )

    async def event_generator() -> AsyncIterator[str]:
        active_provider: str | None = None
        active_model: str | None = None
        active_client: Any = None
        meta_sent = False
        aborted = False
        tools_used: list[str] = []
        full_assistant_parts: list[str] = []

        try:
            article = search_help(user_message)
            if article:
                tools_used.append("search_help")
                full_assistant_parts.append(article)
                yield _sse_event("delta", {"text": article})
            for round_idx in range(0 if article else MAX_TOOL_ROUNDS + 1):
                if await request.is_disconnected():
                    aborted = True
                    return

                allow_tools = bool(tool_declarations) and round_idx < MAX_TOOL_ROUNDS
                stream = None

                if active_client is None:
                    last_exc: Exception | None = None
                    for candidate in providers:
                        try:
                            candidate_model = resolve_model(body.tier, candidate)
                            candidate_client = await asyncio.to_thread(
                                _get_client_for_provider, candidate
                            )
                            kwargs: dict[str, Any] = {
                                "model": candidate_model,
                                "messages": llm_messages,
                                "max_tokens": settings.llm_max_output_tokens,
                                "extra_body": {"reasoning_effort": "low"},
                            }
                            if allow_tools:
                                kwargs["tools"] = tool_declarations
                                kwargs["tool_choice"] = "auto"
                            stream = await asyncio.to_thread(
                                _open_completion_stream,
                                candidate_client,
                                kwargs,
                                timeout_s,
                            )
                            active_provider = candidate
                            active_model = candidate_model
                            active_client = candidate_client
                            break
                        except Exception as exc:  # noqa: BLE001
                            last_exc = exc
                            logger.warning(
                                "LLM stream initialization failed for provider=%s (%s)",
                                candidate,
                                type(exc).__name__,
                            )
                    if stream is None:
                        raise last_exc or RuntimeError("No se pudo iniciar el stream LLM.")
                else:
                    assert active_model is not None
                    kwargs = {
                        "model": active_model,
                        "messages": llm_messages,
                        "max_tokens": settings.llm_max_output_tokens,
                        "extra_body": {"reasoning_effort": "low"},
                    }
                    if allow_tools:
                        kwargs["tools"] = tool_declarations
                        kwargs["tool_choice"] = "auto"
                    stream = await asyncio.to_thread(
                        _open_completion_stream,
                        active_client,
                        kwargs,
                        timeout_s,
                    )

                if not meta_sent:
                    yield _sse_event(
                        "meta",
                        {
                            "session_id": session_id,
                            "model": active_model,
                            "provider": active_provider,
                        },
                    )
                    meta_sent = True

                round_text_parts: list[str] = []
                tool_calls_acc: dict[int, dict[str, Any]] = {}

                try:
                    stream_iter = iter(stream)
                    while True:
                        if await request.is_disconnected():
                            aborted = True
                            return

                        chunk = await asyncio.to_thread(_next_chunk, stream_iter)
                        if chunk is _CHUNK_SENTINEL:
                            break

                        if await request.is_disconnected():
                            aborted = True
                            return

                        choices = getattr(chunk, "choices", None)
                        if not choices:
                            continue
                        delta = getattr(choices[0], "delta", None)
                        if delta is None:
                            continue

                        content_piece = getattr(delta, "content", None)
                        if isinstance(content_piece, str) and content_piece:
                            round_text_parts.append(content_piece)
                            full_assistant_parts.append(content_piece)
                            yield _sse_event("delta", {"text": content_piece})

                        delta_tool_calls = getattr(delta, "tool_calls", None)
                        if delta_tool_calls:
                            for tc in delta_tool_calls:
                                idx = int(getattr(tc, "index", 0) or 0)
                                entry = tool_calls_acc.setdefault(
                                    idx,
                                    {
                                        "id": f"call_{round_idx}_{idx}",
                                        "name": "",
                                        "arguments": "",
                                    },
                                )
                                # Vertex exige la firma opaca de la llamada en la siguiente ronda.
                                extra = getattr(tc, "extra_content", None)
                                if extra:
                                    entry["extra_content"] = extra
                                tc_id = getattr(tc, "id", None)
                                if tc_id:
                                    entry["id"] = tc_id
                                fn = getattr(tc, "function", None)
                                if fn is not None:
                                    fn_name = getattr(fn, "name", None)
                                    if fn_name:
                                        entry["name"] += fn_name
                                    fn_args = getattr(fn, "arguments", None)
                                    if fn_args:
                                        entry["arguments"] += fn_args
                finally:
                    await asyncio.to_thread(_close_stream, stream)

                if not tool_calls_acc or not allow_tools:
                    break

                ordered_calls = [tool_calls_acc[idx] for idx in sorted(tool_calls_acc)]
                round_text = "".join(round_text_parts)
                llm_messages.append(
                    {
                        "role": "assistant",
                        "content": round_text or None,
                        "tool_calls": [
                            {
                                "id": tc["id"],
                                **({"extra_content": tc["extra_content"]} if "extra_content" in tc else {}),
                                "type": "function",
                                "function": {
                                    "name": tc["name"],
                                    "arguments": tc["arguments"] or "{}",
                                },
                            }
                            for tc in ordered_calls
                        ],
                    }
                )

                for tc in ordered_calls:
                    if await request.is_disconnected():
                        aborted = True
                        return

                    tool_name = tc["name"]
                    call_id = tc["id"]
                    raw_args_str = tc["arguments"].strip()
                    parse_error: str | None = None
                    parsed_args: dict[str, Any] = {}
                    if raw_args_str:
                        try:
                            loaded = json.loads(raw_args_str)
                            if isinstance(loaded, dict):
                                parsed_args = loaded
                            else:
                                parse_error = "Los argumentos de la herramienta deben ser un objeto JSON."
                        except json.JSONDecodeError:
                            parse_error = "Argumentos JSON inválidos para la herramienta."

                    yield _sse_event(
                        "tool_call",
                        {
                            "id": call_id,
                            "name": tool_name,
                            "arguments": _sanitize_tool_args_for_sse(parsed_args),
                        },
                    )

                    if parse_error is not None:
                        llm_tool_output = json.dumps({"ok": False, "error": parse_error})
                        sse_result = {
                            "id": call_id,
                            "name": tool_name,
                            "status": "error",
                            "summary": parse_error,
                        }
                    else:
                        try:
                            raw_result = await _invoke_execute_tool(tool_name, parsed_args, tool_ctx)
                            llm_tool_output, sse_result = _summarize_tool_result(
                                call_id, tool_name, raw_result
                            )
                        except Exception as exc:  # noqa: BLE001
                            logger.warning(
                                "Tool execution failed for tool=%s (%s)",
                                tool_name,
                                type(exc).__name__,
                            )
                            err_msg = "No se pudo ejecutar la herramienta solicitada."
                            llm_tool_output = json.dumps({"ok": False, "error": err_msg})
                            sse_result = {
                                "id": call_id,
                                "name": tool_name,
                                "status": "error",
                                "summary": err_msg,
                            }

                    if tool_name and tool_name not in tools_used:
                        tools_used.append(tool_name)

                    yield _sse_event("tool_result", sse_result)
                    llm_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": llm_tool_output,
                        }
                    )

            if aborted or await request.is_disconnected():
                return

            final_text = "".join(full_assistant_parts).strip()
            assistant_turn = await append_turn(
                user_id,
                session_id,
                role="assistant",
                content=final_text,
                modality="text",
                tools_used=tools_used,
                portfolio_authorized=body.portfolio_authorized,
            )
            yield _sse_event(
                "done",
                {
                    "message_id": assistant_turn.id,
                    "tools_used": tools_used,
                },
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("Chat stream error (%s)", type(exc).__name__)
            yield _sse_event(
                "error",
                {"detail": "Error al generar la respuesta de Wiel AI. Intentá nuevamente."},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/status")
async def ai_status(response: Response) -> dict[str, Any]:
    settings = get_settings()
    summary = get_llm_config_summary()
    live_model = settings.vertex_live_model
    max_duration_sec = int(getattr(settings, "ai_voice_max_duration_sec", 600))
    response.headers["Cache-Control"] = "no-store"
    return {
        "provider": summary["provider"],
        "vertex_enabled": summary["vertex_enabled"],
        "gemini_fallback_configured": bool(settings.gemini_api_key),
        "chat_model": resolve_model("flash"),
        "guard_model": guard.MODEL,
        "chat_models": summary["models"],
        "live_model": live_model,
        "live_location": settings.vertex_live_location,
        "supported_voices": SUPPORTED_VOICES,
        "max_duration_sec": max_duration_sec,
        "limits": get_ai_limits(),
        "project": summary["project"],
        "location": summary["location"],
    }


@router.get("/sessions/{session_id}", response_model=SessionRecord)
async def get_ai_session(session_id: str, request: Request, response: Response) -> SessionRecord:
    validated_session_id = _validate_session_id(session_id)
    user_id = _resolve_user_id(request, validated_session_id)
    record = await get_session(user_id, validated_session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Sesión no encontrada.")
    response.headers["Cache-Control"] = "no-store"
    return record


@router.delete("/sessions/{session_id}")
async def delete_ai_session(session_id: str, request: Request, response: Response) -> dict[str, Any]:
    validated_session_id = _validate_session_id(session_id)
    user_id = _resolve_user_id(request, validated_session_id)
    deleted = await delete_session(user_id, validated_session_id)
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "deleted" if deleted else "not_found",
        "deleted": deleted,
        "session_id": validated_session_id,
    }
