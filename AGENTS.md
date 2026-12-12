# AGENTS.md

Guía para agentes (y humanos) que trabajan en **Wiel**.

## Proyecto
**Wiel** es una app de inversiones. Usa el MCP de **InvertirOnline (IOL)** para operar y consultar datos de mercado.

| Capa | Stack | Carpeta |
|---|---|---|
| Frontend | Next.js + TypeScript | `frontend/` |
| Backend | Python + FastAPI | `backend/` |
| Integración | MCP de InvertirOnline | — |
| Infra | Google Cloud + Terraform | `infra/` (a crear) |
| CI/CD | GitHub Actions | `.github/workflows/` |

## Flujo de trabajo con git
- `main` es la rama protegida: **nunca se commitea directo a `main`**.
- Cada tarea va en **su propia rama** (`feat/...`, `fix/...`, `chore/...`, `docs/...`).
- **Commits atómicos por tarea**: un commit = un cambio lógico y completo.
- Todo se sube a la rama de la tarea y se **abre un Pull Request** hacia `main` para mergear.
- Los commits terminan con la línea de atribución `Co-Authored-By` correspondiente.
- Mensajes de commit en formato convencional: `tipo(alcance): descripción`.

## Trabajo en paralelo (varias personas y agentes a la vez)
Varias personas y agentes trabajan simultáneamente en el repo. Por eso:

- **Nunca asumir que la rama o la carpeta actual está libre.** Puede haber otro agente usándola.
- **Cada agente crea su propio `git worktree` y su propia rama** para cada tarea, partiendo de `origin/main` actualizado:
  ```
  git fetch
  git worktree add ../dragonfly-iol-wt-<tarea> -b <tipo>/<tarea> origin/main
  ```
- Trabajar **solo dentro de su worktree**; no tocar el directorio principal ni worktrees de otros.
- Al terminar: **commit y push** de la rama, y abrir el PR hacia `main`.
- Cuando el PR se mergea o se descarta, limpiar: `git worktree remove ../dragonfly-iol-wt-<tarea>`.
- Antes de pushear, traer cambios de `main` (`git fetch` + rebase o merge) para evitar conflictos, sobre todo en `PENDING.md` y `LASTCONTEXT.md`, que tocan todos.
- Nunca usar `git push --force` sobre ramas ajenas ni sobre `main`.

## Archivos de seguimiento (actualización automática)
Al **terminar cada tarea**, el agente debe actualizar sin que se lo pidan:

| Archivo | Qué contiene | Qué hacer al terminar una tarea |
|---|---|---|
| `PENDING.md` | Todas las tareas pendientes, priorizadas | Quitar/marcar la tarea hecha y sumar las nuevas que hayan surgido |
| `LASTCONTEXT.md` | Resumen de lo último que se hizo | Reescribirlo con lo realizado, decisiones y próximos pasos |

Estas actualizaciones van incluidas en el commit de la tarea (o en uno propio inmediato) dentro de la misma rama.

## Deploy e infraestructura
- Deploy en **Google Cloud**, definido con **Terraform**.
- Pipelines con **GitHub Actions**.
- Nada de secretos en el repo: credenciales de IOL y de GCP van en GitHub Secrets / Secret Manager.

## Tests
**No se escriben tests** por ahora (decisión del equipo por falta de tiempo). No agregar suites ni exigirlas en CI.

## Convenciones
- Frontend: TypeScript estricto, componentes en `frontend/`.
- Backend: FastAPI, tipado con Pydantic, código en `backend/`.
- Idioma de la documentación: español.
