-- Bot en la nube (modo tick): estado por usuario, órdenes simuladas, auditoría y caché de mercado.
-- Se aplica solo al primer uso (bot_cloud.ensure_schema); es idempotente. No toca backend/db/schema.sql.
SELECT pg_advisory_xact_lock(7732);

CREATE TABLE IF NOT EXISTS bot_cloud_state (
    user_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    plan jsonb NOT NULL,
    running boolean NOT NULL DEFAULT false,
    state jsonb NOT NULL DEFAULT '{}'::jsonb,   -- estado del monitor (efectivo, posiciones, eventos...)
    stop_reason text,
    last_status text,
    last_error text,
    consecutive_errors integer NOT NULL DEFAULT 0,
    last_tick_at timestamptz,
    started_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS bot_cloud_state_running_idx ON bot_cloud_state (running) WHERE running;

-- Órdenes simuladas (PAPER). La clave idempotente evita duplicarlas si el tick se repite.
CREATE TABLE IF NOT EXISTS bot_cloud_orders (
    id bigserial PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    idem_key text NOT NULL,                      -- símbolo:lado:barra (hora de la cotización)
    symbol text NOT NULL,
    side text NOT NULL CHECK (side IN ('COMPRA', 'VENTA')),
    price double precision NOT NULL,
    qty double precision NOT NULL,
    pnl double precision,
    strategy text,
    reason text,
    bar_time text,
    executed_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, idem_key)
);
CREATE INDEX IF NOT EXISTS bot_cloud_orders_user_idx ON bot_cloud_orders (user_id, executed_at DESC);

CREATE TABLE IF NOT EXISTS bot_cloud_audit (
    id bigserial PRIMARY KEY,
    user_id uuid REFERENCES users (id) ON DELETE CASCADE,
    at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    kind text NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS bot_cloud_audit_user_idx ON bot_cloud_audit (user_id, at DESC);

CREATE TABLE IF NOT EXISTS bot_cloud_ticks (
    id bigserial PRIMARY KEY,
    started_at timestamptz NOT NULL,
    finished_at timestamptz,
    duration_ms integer,
    users_total integer NOT NULL DEFAULT 0,
    users_ok integer NOT NULL DEFAULT 0,
    users_skipped integer NOT NULL DEFAULT 0,
    users_error integer NOT NULL DEFAULT 0,
    note text
);
CREATE INDEX IF NOT EXISTS bot_cloud_ticks_started_idx ON bot_cloud_ticks (started_at DESC);

-- Velas diarias públicas compartidas entre usuarios (no contienen datos de ninguna cuenta).
CREATE TABLE IF NOT EXISTS bot_cloud_history (
    symbol text PRIMARY KEY,
    bars jsonb NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Configuración global. Apagado global: INSERT ... ('global_off', '1').
CREATE TABLE IF NOT EXISTS bot_cloud_config (
    key text PRIMARY KEY,
    value text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
