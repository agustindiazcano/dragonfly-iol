# Nueve tareas para la demo de Wiel

## Estado tras el PR #54

Los nueve entregables del reparto original están en main. El PR #45 aporta la simulación auditada, #46 conecta FastMCP local y #47 integra las reglas DSL diarias. Los PR #48 a #53 aportan la demo offline, el cálculo de cantidades, los snapshots intradiarios, las señales, las sesiones y el ranking histórico.

## Integración verificada en local

Se combinaron los cambios de los PR #55 (motor intradiario), #56 (carga sintética), #57 (API local) y #58 (despacho y simulador diario) en un worktree temporal sobre 7cd3cc5. Integrar #55 antes de #58. Las instrucciones de uso están en backend/app/ingestion/intraday_demo.md y docs/integracion-demo.md de esas ramas.

Con PostgreSQL 16.16 y SYN_INTRADAY, la consulta de ranking y los indicadores coincidieron entre FastAPI y FastMCP. Los timestamps de los indicadores representan el mismo instante en UTC y en UTC−3. Los informes completos de backtest fueron idénticos en ambos clientes. Se obtuvieron 69 puntos en 5m y 23 en 15m con cierre a las 16:45 de Buenos Aires. Una simulación PAPER y su reintento con la misma clave dejaron una sola fila. También se verificó el Top 10 dinámico con diez símbolos sintéticos.

La pantalla y los históricos de mercado siguen pendientes de validación. No se usaron credenciales de IOL. El siguiente reparto se conserva como referencia histórica. No volver a lanzar estas tareas.

## Plan original sobre a28326a

## Coordinación con Lucas y Balta

La terminal de lectura entró por #13 y #23. El monitor #35 ya se integró. Gemini #30, MCP HTTP #42 y la página de conexión #44 siguen abiertos en este corte. Lucas debe coordinar el orden de integración de main.py y los cambios compartidos de interfaz. Falta verificar la entrega móvil de alertas. Dots recibe un archivo local según #35.

El PR #34 ya aporta el router diario. Proponemos que Lucas registre los routers de backtest y quant solo en local y confirme con Balta el [contrato de la terminal](integracion-demo.md), especialmente la comisión de ida y vuelta, la asignación por símbolo y las métricas nulas. El motor HTTP de #42 y el backtest del monitor tienen implementaciones propias. Comparar los mismos datos, costos y reglas antes de presentar resultados como equivalentes.

## Codex

1. **FastMCP local**. Único responsable de backend/app/mcp_server/server.py. Sustituir PendingBacktestRunner por un adaptador de run_backtest. Comparar el informe diario con el del simulador para WEIGHTED_SCORE, FIXED y daytrading desactivado. Comprobar historial insuficiente y parámetros incompatibles. Incorporar el adaptador de la tarea 2 cuando esté disponible.
2. **Simulación auditada**. Crear backend/app/mcp_server/paper_adapter.py con la interfaz PaperOrderExecutor e inyectarlo manualmente en create_mcp_server. Usar execution/paper.py y execution/audit.py. Exigir precio y cantidad, usar hora UTC y verificar en PostgreSQL 16 que una clave repetida devuelve DUPLICATE con una sola fila. Comprobar rechazo por límites y bloqueo de dry_run=False antes de escribir.
3. **Integración del simulador**. Único responsable de backend/app/backtest/runner.py. Preparar primero la separación del flujo diario y acordar firmas con A–E. Integrar por etapas los módulos disponibles sin habilitar opciones incompletas. Acordar mercado para TOP_10_VOLUME porque BacktestConfig no lo especifica. Dejar explícitos los pendientes de macro histórica y 1h. Integrar CUSTOM_DSL diario en feat/backtest-integracion.

## Prompt para Claude Code

Trabajás en Wiel, repo agustindiazcano/dragonfly-iol. Coordiná seis agentes en paralelo para la demo local. Leé AGENTS.md, PLANIFICACION.md, PENDING.md, LASTCONTEXT.md y docs/integracion-demo.md. Hacé git fetch origin, git worktree list y gh pr list. Revisá ramas remotas y PR recientes antes de asignar. Si hay trabajo equivalente, informalo y evitá duplicarlo. Cada agente crea su rama feat/<tarea> y worktree hermano propio desde origin/main actualizado. Trabajen solo allí. Las rutas siguientes parten de backend/.

- A · app/ingestion/intraday_snapshots.py. Generar snapshots de 5m y 15m con velas cerradas, RVOL por franja y persistencia idempotente. Verificar que recalcular no altere los diarios.
- B · app/backtest/universe.py. Resolver Top 10/20 histórico con quant.readings.read_rankings por mercado y ventana explícitos. Exigir ranking_date anterior a la sesión. Informar faltantes y verificar que un ranking futuro jamás cambie el resultado.
- C · app/backtest/session.py. Adaptar quant/daytrading.py a una secuencia de velas. Verificar horarios locales, bloqueo inicial de 15 minutos, RVOL, ADR, cierre EOD y última vela ausente. Documentar cómo evitar ejecutar después del cierre.
- D · app/backtest/signals.py. Usar quant/strategies.py para momentum y reversión con datos disponibles hasta la señal. Recibir el universo como entrada. Verificar cuartil, semivida y ausencia de historial.
- E · app/backtest/sizing.py. Adaptar volatilidad objetivo y Quarter-Kelly de quant/strategies.py. Usar solo operaciones cerradas previas, respetar caja y costos y verificar tamaño cero sin ventaja o datos suficientes.
- F · demo/. Conectar los tres escenarios sintéticos existentes a quant/analysis.py y a simulación con auditoría en memoria. Mantener texto y JSON, etiquetas sintéticas y ejecución offline. Verificar apertura, veto por costos y veto FOMC.

Firmas iniciales propuestas por el integrador de Codex en feat/backtest-integracion. Revisen las versiones publicadas antes de fijarlas.

- A · materialize_intraday_snapshots(conn, *, symbol, timeframe, start, end) devuelve la cantidad procesada en UTC [start, end).
- B · resolve_universe(conn, *, market, session_date, window_days, top_n) devuelve list[VolumeRank].
- C · evaluate_session(*, bars, snapshots, session_open, session_close, rank, commission_bps) devuelve decisiones por barra con horarios UTC y costos de ida y vuelta.
- D · evaluate_signal(*, mode, symbol, closes_by_symbol, universe, as_of, in_position, bars_held, time_stop_bars) devuelve HOLD, OPEN_LONG o CLOSE y el plazo de salida en barras.
- E · position_size(*, method, cash, price, one_way_total_rate, closes, closed_trades, target_vol, window, min_trades) devuelve cantidad fraccionaria. Usar tasas decimales.

A–E deben publicar al inicio sus firmas propuestas, unidades y ejemplo mínimo para el integrador de Codex. Trabajen con argumentos explícitos para no depender de otros PR. No editen runner.py, contratos, esquema, MCP, frontend, main.py, bot, alertas ni ramas ajenas. No envíen órdenes, cambien permisos, usen secretos, desplieguen ni modifiquen la nube. Solo PAPER con dry_run=True. Sin suites de tests. Validación manual local y documentación en español. Cada agente actualiza PENDING.md y LASTCONTEXT.md, conserva aportes concurrentes, hace commit convencional con Co-Authored-By correspondiente, fetch y rebase sobre origin/main antes del push y abre PR a main. Escaloná los cierres para resolver conflictos de seguimiento. Entregá enlaces, evidencia manual, dependencias y bloqueos. No declares integración completa por haber entregado un módulo.

## Cierre conjunto

Primero validar en PostgreSQL local el mismo activo y fecha en SQL, API y MCP. Después recorrer Top 10, betas, régimen, backtest intradiario con comisiones y cierre EOD, simulación y reintento auditado. Comprobar la lectura de cartera por el MCP oficial sin cambiar permisos. Ensayar los tres escenarios offline por separado.
