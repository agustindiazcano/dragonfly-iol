from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import check_postgres_health
from app.llm.vertex import get_llm_config_summary

settings = get_settings()

app = FastAPI(
    title="Wiel API",
    version="0.1.0",
    description="Backend FastAPI de Wiel con PostgreSQL y Vertex AI (Gemini 4 Neon, Carbon y Hydrogen).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": settings.service_name, "status": "running"}


def _health_response() -> JSONResponse:
    vertex_info = get_llm_config_summary()
    try:
        postgres_info = check_postgres_health()
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": settings.service_name,
                "postgres": postgres_info,
                "vertex_ai": vertex_info,
            },
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "service": settings.service_name,
                "postgres": {
                    "status": "error",
                    "error": str(exc),
                },
                "vertex_ai": vertex_info,
            },
        )


@app.get("/health")
def health() -> JSONResponse:
    return _health_response()


@app.get("/api/health")
def api_health() -> JSONResponse:
    return _health_response()
