import time
from typing import Any

import psycopg

from app.config import get_settings


def get_connection() -> psycopg.Connection[Any]:
    settings = get_settings()
    if settings.database_url:
        return psycopg.connect(settings.database_url, connect_timeout=5)

    kwargs: dict[str, Any] = {
        "host": settings.db_host,
        "dbname": settings.db_name,
        "user": settings.db_user,
        "password": settings.db_password,
        "connect_timeout": 5,
    }
    if not settings.db_host.startswith("/"):
        kwargs["port"] = settings.db_port
    return psycopg.connect(**kwargs)


def check_postgres_health() -> dict[str, Any]:
    settings = get_settings()
    connection_mode = (
        "database_url"
        if settings.database_url
        else ("cloudsql_socket" if settings.db_host.startswith("/cloudsql/") else "tcp")
    )
    started = time.perf_counter()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1, current_database(), version(), now()")
            row = cur.fetchone()
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return {
        "status": "ok",
        "database": row[1] if row else settings.db_name,
        "version": row[2] if row else None,
        "server_time": row[3].isoformat() if row and row[3] else None,
        "latency_ms": latency_ms,
        "connection_mode": connection_mode,
    }
