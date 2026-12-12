# Ejemplos de los contratos de Wiel

Estos archivos contienen datos ficticios del activo DEMO para el desarrollo del MCP propio y del frontend hasta el Sync Point 1. Cada archivo contiene un objeto JSON que se puede leer directamente desde disco.

| Archivo | Modelo Pydantic |
|---|---|
| [indicator_snapshot.json](indicator_snapshot.json) | `IndicatorSnapshot` |
| [beta_recommendation.json](beta_recommendation.json) | `BetaRecommendation` |
| [score_result.json](score_result.json) | `ScoreResult` |
| [custom_strategy_dsl.json](custom_strategy_dsl.json) | `CustomStrategyDSL` |
| [backtest_config.json](backtest_config.json) | `BacktestConfig` |
| [backtest_report.json](backtest_report.json) | `BacktestReport` |

El reporte corresponde a la configuración de ejemplo, que incluye la estrategia DSL. La curva de capital contiene el saldo inicial y el saldo al cierre de cada operación. El Sharpe figura como `null` porque la curva solo muestra esos tres puntos y no incluye retornos a intervalos regulares. Los timestamps usan el desplazamiento `-03:00`.

Los ejemplos siguen los modelos de `backend/app/schemas/contracts.py` del [PR #5](https://github.com/agustindiazcano/dragonfly-iol/pull/5). Con ese archivo presente en el checkout, desde la raíz del repositorio se puede validar, por ejemplo, el reporte con Pydantic 2.

```python
from pathlib import Path

from backend.app.schemas.contracts import BacktestReport

report = BacktestReport.model_validate_json(
    Path("backend/mocks/backtest_report.json").read_text(encoding="utf-8")
)
```
