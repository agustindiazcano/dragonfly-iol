"""Demo local reproducible de Wiel con datos sintéticos y módulos reales del backend.

Este paquete NO se conecta a InvertirOnline (IOL), servicios en la nube ni
PostgreSQL, y NO emite órdenes reales. Todos los activos y series generadas son
estrictamente sintéticos y determinísticos (``is_synthetic=True``).
"""

from demo.synthetic_data import (
    SYNTHETIC_DATA_NOTICE,
    SyntheticCandle,
    SyntheticScenarioDataset,
    build_all_synthetic_scenarios,
    build_fomc_scenario_dataset,
    build_sideways_scenario_dataset,
    build_trend_scenario_dataset,
)

__all__ = [
    "SYNTHETIC_DATA_NOTICE",
    "SyntheticCandle",
    "SyntheticScenarioDataset",
    "build_all_synthetic_scenarios",
    "build_fomc_scenario_dataset",
    "build_sideways_scenario_dataset",
    "build_trend_scenario_dataset",
]
