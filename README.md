# Wiel

App de inversiones que usa el MCP de [InvertirOnline](https://www.invertironline.com/).

## Stack
- **Frontend:** Next.js + TypeScript (`frontend/`)
- **Backend:** Python + FastAPI (`backend/`)
- **Deploy:** Google Cloud con Terraform
- **CI/CD:** GitHub Actions

## Estructura
```
backend/    API FastAPI
frontend/   App Next.js
AGENTS.md   Reglas de trabajo
PENDING.md  Tareas pendientes
LASTCONTEXT.md  Último contexto de trabajo
```

## Flujo de trabajo
Una rama por tarea, commits atómicos y PR hacia `main`. Detalles en [AGENTS.md](AGENTS.md).

## Ver la cuenta IOL desde la terminal local

Desde la raíz, instalá el backend con Python 3.11 o posterior.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1
```

Usá esta configuración en una máquina local de un único usuario. El SDK guarda los tokens en `backend/.iol/`, excluido de Git. El backend también acepta un token OAuth del MCP mediante la variable `IOL_MCP_ACCESS_TOKEN`.

En otra terminal, desde la raíz:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --hostname 127.0.0.1
```

Abrí `http://127.0.0.1:3000` y entrá en **Cuenta IOL** dentro de la cartera. Pulsá **Vincular IOL** y elegí **Solo lectura** en IOL. El consentimiento es independiente del de Codex y usa el puerto local 8765 durante cinco minutos. Volvé a Wiel, elegí Argentina o Estados Unidos y pulsá **Actualizar**. Esta vista local consulta `get_portfolio` del [MCP oficial de IOL](https://mcp.invertironline.com/documentacion-tecnica).

### Datos de la terminal

La terminal local usa exclusivamente el MCP de IOL para los datos financieros. El backend admite únicamente las siete consultas enumeradas en `ReadTool`. No acepta nombres de herramientas desde el navegador. Las rutas de IOL se excluyen de Cloud Run y el proxy de Next.js se limita al desarrollo local.

- `get_asset_quote` trae el último precio T+1, la variación diaria, el volumen nominal y los niveles del libro. Se consulta cada 30 segundos después de la respuesta. El detalle del activo muestra la fecha y hora informadas por IOL en horario argentino. Las minigráficas acumulan observaciones de esta sesión.
- `get_options_chain` selecciona hasta cuatro contratos vigentes de GGAL del vencimiento más próximo, ordenados por cercanía al precio del subyacente. Se omiten los instrumentos sin cotización.
- `get_price_history` trae velas diarias de los últimos 240 días. Las velas intradiarias se calculan a partir de las transacciones del día de `get_intraday_prices`. Los intervalos sin transacciones quedan vacíos. Se actualizan cada minuto.
- `get_portfolio` devuelve saldos, posiciones y valuaciones por país. `get_access_mode` informa el permiso otorgado en IOL. Wiel solo consulta, incluso si la conexión tiene permisos más amplios. `get_activities` devuelve los movimientos y operaciones de los últimos 30 días.
- Los indicadores, alertas, consultas del chat y cálculos hipotéticos son locales. La terminal no genera órdenes, no mueve fondos y no cambia el permiso de la cuenta.

El directorio de OAuth se puede indicar mediante `WIEL_AUTH_DIR` para reutilizar una autorización local entre worktrees del mismo usuario. Usar un único proceso de FastAPI por directorio.

## Conectar el MCP de Wiel en 1 comando (Claude, ChatGPT, Gemini, Antigravity)

Wiel expone su propio servidor **FastMCP (Streamable HTTP)** en `/mcp` (en Cloud Run: `https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp`, o en local: `http://127.0.0.1:8000/mcp`).

- **Claude Code:**
  ```bash
  claude mcp add --transport http wiel https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp
  ```
- **Gemini CLI:**
  ```bash
  gemini mcp add --transport http wiel https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp
  ```
- **Antigravity (`~/.gemini/config/mcp_config.json`):**
  ```json
  {
    "mcpServers": {
      "wiel": {
        "url": "https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp"
      }
    }
  }
  ```
- **Claude Desktop / ChatGPT (Custom Connector / MCP remoto):** pegar la URL `https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp`.

Herramientas disponibles (determinísticas, solo lectura o simulación `dry_run=True`):
`analyze_asset`, `get_macro_betas`, `get_top_volume`, `run_configurable_backtest`, `evaluate_strategy_dsl`, `simulate_deterministic_order`, `get_system_capabilities`.

## Tests
No hay tests por el momento.
