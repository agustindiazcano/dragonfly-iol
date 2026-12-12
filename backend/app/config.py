from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ModelTier = Literal["flash", "carbon", "neon", "hydrogen", "large", "medium", "fast"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    service_name: str = "wiel-api"
    port: int = 8080
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8080"

    # Google Cloud & Vertex AI
    gcp_project_id: str = "nasa-tango-horizon"
    gcp_region: str = "us-central1"
    vertex_location: str = "global"
    vertex_enabled: bool = True
    llm_provider: Literal["vertex", "gemini"] = "vertex"
    llm_fast_timeout_ms: int = 8000
    llm_default_timeout_ms: int = 20000
    llm_max_output_tokens: int = 1500

    # Vertex AI Gemini 4 models (Carbon, Neon, Hydrogen)
    vertex_model_carbon: str = "google/gemini-4-carbon"
    vertex_model_flash: str = "google/gemini-3.5-flash"
    vertex_model_neon: str = "google/gemini-4-neon"
    vertex_model_hydrogen: str = "google/gemini-4-hydrogen"
    vertex_model_large: str = "google/gemini-4-carbon"
    vertex_model_medium: str = "google/gemini-4-neon"
    vertex_model_fast: str = "google/gemini-4-hydrogen"

    # Optional direct Google AI Studio / Gemini API fallback
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    gemini_model_carbon: str = "gemini-4-carbon"
    gemini_model_flash: str = "gemini-3.5-flash"
    gemini_model_neon: str = "gemini-4-neon"
    gemini_model_hydrogen: str = "gemini-4-hydrogen"

    # Gemini Live API (bidirectional voice)
    vertex_live_location: str = "us-central1"
    vertex_live_model: str = "gemini-3.8-live"
    gemini_live_model: str = "gemini-4-live"

    # AI Assistant Guardrails & Session Limits
    ai_max_turns_per_session: int = 40
    ai_max_message_chars: int = 4000
    ai_session_ttl_seconds: int = 1800
    ai_rate_limit_per_minute: int = 20
    ai_voice_max_duration_sec: int = 600

    # Autenticación de usuarios (JWT HS256)
    jwt_secret: str = ""
    jwt_ttl_days: int = 30

    # Conexión de IOL por usuario (OAuth con PKCE) y cifrado de los tokens guardados
    public_api_url: str = "https://wiel-api-yuhr7hkc7q-uc.a.run.app"
    iol_token_key: str = ""

    # Bot en la nube (modo tick, solo PAPER). El tick lo llama Cloud Scheduler con OIDC.
    bot_tick_sa_email: str = ""        # service account de Cloud Scheduler autorizada a llamar al tick
    bot_tick_audience: str = ""        # audiencia del token OIDC (por defecto public_api_url)
    bot_tick_secret: str = ""          # alternativa: secreto compartido (Secret Manager), p. ej. para pruebas
    bot_cloud_disabled: bool = False   # apagado global: el tick no opera y /start responde 503
    bot_tick_budget_seconds: int = 45  # tiempo máximo de un tick
    bot_user_timeout_seconds: int = 25 # tiempo máximo por usuario dentro del tick
    bot_max_errors: int = 5            # errores seguidos tras los cuales el bot de ese usuario se apaga

    # Email transaccional (verificación y recuperación de contraseña) por SMTP
    public_app_url: str = "https://agustindiazcano.github.io/dragonfly-iol/"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    # PostgreSQL (supports TCP locally or Cloud SQL Unix socket /cloudsql/...)
    database_url: str | None = None
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "wiel"
    db_user: str = "wiel_app"
    db_password: str = ""

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def vertex_openai_base_url(self) -> str:
        host = (
            "aiplatform.googleapis.com"
            if self.vertex_location == "global"
            else f"{self.vertex_location}-aiplatform.googleapis.com"
        )
        return (
            f"https://{host}/v1beta1/projects/{self.gcp_project_id}"
            f"/locations/{self.vertex_location}/endpoints/openapi"
        )

    @property
    def vertex_models(self) -> dict[str, str]:
        return {
            "carbon": self.vertex_model_carbon,
            "flash": self.vertex_model_flash,
            "neon": self.vertex_model_neon,
            "hydrogen": self.vertex_model_hydrogen,
            "large": self.vertex_model_large,
            "medium": self.vertex_model_medium,
            "fast": self.vertex_model_fast,
        }

    @property
    def gemini_models(self) -> dict[str, str]:
        return {
            "carbon": self.gemini_model_carbon,
            "flash": self.gemini_model_flash,
            "neon": self.gemini_model_neon,
            "hydrogen": self.gemini_model_hydrogen,
            "large": self.gemini_model_carbon,
            "medium": self.gemini_model_neon,
            "fast": self.gemini_model_hydrogen,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
