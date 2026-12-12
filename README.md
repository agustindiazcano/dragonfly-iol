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

## Tests
No hay tests por el momento.
