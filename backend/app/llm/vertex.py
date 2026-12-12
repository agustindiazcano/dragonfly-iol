from typing import Any

import google.auth
from google.auth.transport.requests import Request
from openai import OpenAI

from app.config import ModelTier, get_settings

CLOUD_PLATFORM_SCOPE = ["https://www.googleapis.com/auth/cloud-platform"]


def _get_vertex_client() -> OpenAI:
    settings = get_settings()
    credentials, _ = google.auth.default(scopes=CLOUD_PLATFORM_SCOPE)
    credentials.refresh(Request())
    if not credentials.token:
        raise RuntimeError("Vertex AI ADC access token unavailable")
    return OpenAI(
        api_key=credentials.token,
        base_url=settings.vertex_openai_base_url,
        max_retries=0,
    )


def _get_gemini_client() -> OpenAI:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    return OpenAI(
        api_key=settings.gemini_api_key,
        base_url=settings.gemini_base_url,
        max_retries=0,
    )


def resolve_model(tier: ModelTier, provider: str | None = None) -> str:
    settings = get_settings()
    selected = provider or settings.llm_provider
    models = settings.vertex_models if selected == "vertex" else settings.gemini_models
    return models[tier]


def chat_completion(
    tier: ModelTier,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int | None = None,
    reasoning_effort: str = "low",
    json_mode: bool = False,
) -> dict[str, Any]:
    """Run a chat completion via Vertex AI (keyless ADC) with optional Gemini API fallback."""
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

    if not providers:
        raise RuntimeError("No LLM provider enabled")

    timeout_s = (
        settings.llm_fast_timeout_ms / 1000.0
        if tier in ("hydrogen", "fast")
        else settings.llm_default_timeout_ms / 1000.0
    )

    last_err: Exception | None = None
    for provider in providers:
        model = resolve_model(tier, provider)
        try:
            client = _get_vertex_client() if provider == "vertex" else _get_gemini_client()
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens or settings.llm_max_output_tokens,
                "extra_body": {"reasoning_effort": reasoning_effort},
            }
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            response = client.chat.completions.create(**kwargs, timeout=timeout_s)
            choice = response.choices[0]
            return {
                "provider": provider,
                "model": model,
                "content": choice.message.content,
                "finish_reason": choice.finish_reason,
            }
        except Exception as exc:  # noqa: BLE001
            last_err = exc

    assert last_err is not None
    raise last_err


def get_llm_config_summary() -> dict[str, Any]:
    settings = get_settings()
    return {
        "provider": settings.llm_provider,
        "vertex_enabled": settings.vertex_enabled,
        "project": settings.gcp_project_id,
        "location": settings.vertex_location,
        "base_url": settings.vertex_openai_base_url,
        "models": {
            "carbon": settings.vertex_model_carbon,
            "flash": settings.vertex_model_flash,
            "neon": settings.vertex_model_neon,
            "hydrogen": settings.vertex_model_hydrogen,
        },
    }
