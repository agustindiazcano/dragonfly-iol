# Simulación intradiaria local

Desde backend, usar PostgreSQL local con el esquema de Wiel, velas, snapshots y ranking previo. El motor lee en una transacción de solo lectura con una vista consistente. No accede a IOL. El despacho de run_backtest y los campos market y ranking_window_days se incorporan con la integración del simulador diario.

```python
from app.backtest.intraday import run_intraday
from app.schemas.contracts import BacktestConfig

config = BacktestConfig(
    symbols=["SYN_INTRADAY"], timeframe="5m", daytrading_enabled=True,
    start_date="2026-03-06", end_date="2026-03-06", initial_capital=100000,
    commission_bps=20, slippage_bps=10,
)
print(run_intraday(config).model_dump_json())
```

## Reglas

- Usar 5m o 15m, FIXED, WEIGHTED_SCORE o CUSTOM_DSL de un símbolo. En score la contribución macro es neutra. Se respeta el veto HIGH_RISK_EVENT persistido.
- Hasta 20 símbolos de un único mercado. El ranking se lee antes de cada fecha con ventana de 30 días por defecto. Los activos explícitos fuera del Top 20 conservan efectivo. TOP_10_VOLUME exige mercado y diez filas previas. Se divide la caja en partes iguales al comienzo de cada rueda.
- Velas y snapshots se unen por apertura. El motor suma el intervalo para evaluar la señal al cierre. Una entrada habilitada usa la apertura de la próxima vela contigua. Los filtros de sesión aplican 15 minutos de bloqueo inicial, RVOL mínimo 1,3 y ADR de al menos cuatro veces los costos de ida y vuelta.
- Primero se evalúan los stops sobre la vela. A 15 minutos del cierre regular se liquida al cierre de esa vela, sin esperar otra apertura. Para BCBA son las 16:45 de Buenos Aires. La curva termina ahí. Sharpe usa 252 ruedas por la cantidad de barras simuladas por rueda.
- El calendario se infiere de las fechas con velas. Se usan los horarios regulares de session.py con zonas IANA. No se detectan ruedas totalmente ausentes ni se modelan cierres especiales. Se exige continuidad desde la apertura hasta el corte. Si faltan velas, snapshots, ranking o indicadores utilizables, se informa historial insuficiente sin inventar precios.

## Verificación manual

Con PostgreSQL 16 y la serie sintética SYN_INTRADAY del 6 de marzo se obtuvieron 69 puntos en 5m y 23 en 15m. En ambos casos la salida fue a las 19:45 UTC. Con 100 puntos básicos de comisión y 10 de deslizamiento se bloquearon las entradas por costos. También se comprobó el rechazo por ranking ausente y rueda incompleta.
