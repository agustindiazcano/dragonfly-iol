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

## Tests
No hay tests por el momento.
