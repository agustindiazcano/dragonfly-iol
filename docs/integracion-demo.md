# Integración de la demo local de Wiel

Revisión de `main` en `8c50257` y de la simulación de `feat/bot-ranking-alertas` en `7b3229e`. La demo termina con una operación simulada y auditada. Quedan fuera las órdenes reales, el acceso multiusuario en la nube y la fase 4.

## Qué funciona y qué falta

| Área | Evidencia en main | Criterio de cierre |
|---|---|---|
| Datos | Los comandos de ingestión guardan velas, snapshots diarios con betas y régimen, y rankings por mercado en PostgreSQL. | Comparar un mismo símbolo, fecha y ventana en SQL, API y MCP. Confirmar la cobertura de históricos antes de la demo. |
| Terminal | Los PR #13 y #23 aportan la terminal y consultas locales a IOL. | Integrar la simulación de Lucas y resolver los cambios comunes con #30 en main.py, TerminalContext y AgentDrawer. Verificar que la cartera siga siendo de solo lectura. |
| Estrategias | Hay módulos para señales, macro, riesgo, DSL y métricas. | Pasar de señales a operaciones simuladas con costos y verificar cierres y límites. Distinguir el ranking histórico del ranking en vivo. |
| Doble MCP | Está el cliente oficial de IOL. | Conectar FastMCP local a los servicios y recorrer C5 con auditoría en modo PAPER. |

## Acuerdo pendiente con Lucas

Propuesta para un primer recorrido de `POST /backtest/run` con `BacktestConfig` y `BacktestReport` de [contracts.py](../backend/app/schemas/contracts.py). Registrar el router solo en el entorno local cuando se acuerde quién integra `backend/app/main.py`. Verificar primero que haya velas y snapshots del período para el símbolo elegido.

```json
{
  "symbols": ["GGAL"],
  "timeframe": "1d",
  "start_date": "2026-03-02",
  "end_date": "2026-06-30",
  "initial_capital": 100000,
  "mode": "WEIGHTED_SCORE",
  "daytrading_enabled": false,
  "commission_bps": 50,
  "slippage_bps": 0,
  "sizing_method": "FIXED"
}
```

- En `paper.ts`, cada compra y venta cobra `fee` como porcentaje. Con tarifa simétrica, `commission_bps = 2 × 100 × fee`. Por ejemplo, 0,25 % por lado equivale a 50 puntos básicos de ida y vuelta. No volver a descontar comisiones del retorno neto.
- La UI puede graficar `equity_curve` y listar `trades`. Retorno y drawdown vienen en puntos porcentuales. Multiplicar `win_rate` por 100 para mostrarlo en porcentaje. Mostrar «sin datos» cuando Sharpe, win rate o profit factor sean nulos.
- El contrato no incluye la cantidad fija de acciones de la simulación local. Acordar el tamaño de posición y la equivalencia de estrategias antes de comparar resultados. No convertir silenciosamente una estrategia local a WEIGHTED_SCORE.
- Verificar aparte el intradía con blackout de apertura y cierre EOD. Un recorrido diario con daytrading desactivado no completa C5.

## Orden de integración

1. Revisar los tres PR independientes de lecturas, backtest y estrategias. Conservar los cambios de seguimiento al resolver conflictos. Confirmar las variantes efectivamente soportadas.
2. Conectar la evaluación de señales y la persistencia de configuración. Acordar idempotencia entre ejecución simulada y auditoría antes de conectar FastMCP.
3. Registrar los routers con Lucas, consumirlos desde la terminal y revisar los archivos compartidos con #30. Mantener los permisos actuales.
4. Recorrer Top 10 → betas y régimen → backtest con comisiones → simulación con `dry_run=true` → registro de auditoría. Comprobar que repetir la solicitud no duplique la operación. Ejecutar los tres escenarios C6 y distinguir claramente datos sintéticos de datos de mercado.
