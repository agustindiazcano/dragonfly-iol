# Nueve tareas para la demo de Wiel

Corte de origin/main en a4462da. Este reparto es una propuesta. Cada responsable debe confirmar disponibilidad antes de empezar. El objetivo es completar C5 en local y conservar C6 como alternativa offline.

## Coordinación con Lucas y Balta

La terminal de lectura entró por #13 y #23. El monitor #35, Gemini #30 y MCP HTTP #42 siguen abiertos en este corte. Lucas debe coordinar el orden de integración de main.py y los cambios compartidos de interfaz. Falta verificar la entrega móvil de alertas. Dots recibe un archivo local según #35.

El PR #34 ya aporta el router diario. Proponemos que Lucas registre los routers de backtest y quant solo en local y confirme con Balta el [contrato de la terminal](integracion-demo.md), especialmente la comisión de ida y vuelta, la asignación por símbolo y las métricas nulas. El motor HTTP de #42 y el backtest del monitor tienen implementaciones propias. Comparar los mismos datos, costos y reglas antes de presentar resultados como equivalentes.

## Codex

1. **FastMCP local**. Único responsable de backend/app/mcp_server/server.py. Sustituir PendingBacktestRunner por un adaptador de run_backtest. Comparar el informe diario con el del simulador para WEIGHTED_SCORE, FIXED y daytrading desactivado. Comprobar historial insuficiente y parámetros incompatibles. Incorporar el adaptador de la tarea 2 cuando esté disponible.
2. **Simulación auditada**. Crear backend/app/mcp_server/paper_adapter.py con la interfaz PaperOrderExecutor e inyectarlo manualmente en create_mcp_server. Usar execution/paper.py y execution/audit.py. Exigir precio y cantidad, usar hora UTC y verificar en PostgreSQL 16 que una clave repetida devuelve DUPLICATE con una sola fila. Comprobar rechazo por límites y bloqueo de dry_run=False antes de escribir.
3. **Integración del simulador**. Único responsable de backend/app/backtest/runner.py. Preparar primero la separación del flujo diario y acordar firmas con A–E. Integrar por etapas los módulos disponibles sin habilitar opciones incompletas. Acordar mercado para TOP_10_VOLUME porque BacktestConfig no lo especifica. Dejar explícitos los pendientes de macro histórica, DSL y 1h.

## Prompt para Claude Code

Trabajás en Wiel, repo agustindiazcano/dragonfly-iol. Coordiná seis agentes en paralelo para la demo local. Leé AGENTS.md, PLANIFICACION.md, PENDING.md, LASTCONTEXT.md y docs/integracion-demo.md. Hacé git fetch origin, git worktree list y gh pr list. Revisá ramas remotas y PR recientes antes de asignar. Si hay trabajo equivalente, informalo y evitá duplicarlo. Cada agente crea su rama feat/<tarea> y worktree hermano propio desde origin/main actualizado. Trabajen solo allí. Las rutas siguientes parten de backend/.

- A · app/ingestion/intraday_snapshots.py. Generar snapshots de 5m y 15m con velas cerradas, RVOL por franja y persistencia idempotente. Verificar que recalcular no altere los diarios.
- B · app/backtest/universe.py. Resolver Top 10/20 histórico con quant.readings.read_rankings por mercado y ventana explícitos. Exigir ranking_date anterior a la sesión. Informar faltantes y verificar que un ranking futuro jamás cambie el resultado.
- C · app/backtest/session.py. Adaptar quant/daytrading.py a una secuencia de velas. Verificar horarios locales, bloqueo inicial de 15 minutos, RVOL, ADR, cierre EOD y última vela ausente. Documentar cómo evitar ejecutar después del cierre.
- D · app/backtest/signals.py. Usar quant/strategies.py para momentum y reversión con datos disponibles hasta la señal. Recibir el universo como entrada. Verificar cuartil, semivida y ausencia de historial.
- E · app/backtest/sizing.py. Adaptar volatilidad objetivo y Quarter-Kelly de quant/strategies.py. Usar solo operaciones cerradas previas, respetar caja y costos y verificar tamaño cero sin ventaja o datos suficientes.
- F · demo/. Conectar los tres escenarios sintéticos existentes a quant/analysis.py y a simulación con auditoría en memoria. Mantener texto y JSON, etiquetas sintéticas y ejecución offline. Verificar apertura, veto por costos y veto FOMC.

A–E deben publicar al inicio sus firmas propuestas, unidades y ejemplo mínimo para el integrador de Codex. Trabajen con argumentos explícitos para no depender de otros PR. No editen runner.py, contratos, esquema, MCP, frontend, main.py, bot, alertas ni ramas ajenas. No envíen órdenes, cambien permisos, usen secretos, desplieguen ni modifiquen la nube. Solo PAPER con dry_run=True. Sin suites de tests. Validación manual local y documentación en español. Cada agente actualiza PENDING.md y LASTCONTEXT.md, conserva aportes concurrentes, hace commit convencional con Co-Authored-By correspondiente, fetch y rebase sobre origin/main antes del push y abre PR a main. Escaloná los cierres para resolver conflictos de seguimiento. Entregá enlaces, evidencia manual, dependencias y bloqueos. No declares integración completa por haber entregado un módulo.

## Cierre conjunto

Primero validar en PostgreSQL local el mismo activo y fecha en SQL, API y MCP. Después recorrer Top 10, betas, régimen, backtest intradiario con comisiones y cierre EOD, simulación y reintento auditado. Comprobar la lectura de cartera por el MCP oficial sin cambiar permisos. Ensayar los tres escenarios offline por separado.
