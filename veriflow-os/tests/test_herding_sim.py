import pandas as pd

from config import EXPORT_DIR
from src.herding_sim import run_herding_stress_simulation


def test_run_herding_stress_simulation() -> None:
    summary = run_herding_stress_simulation()

    assert summary["static_liquidity_exhausted"] is True
    assert summary["static_final_liquidity_usd"] == 0.0
    assert summary["veriflow_final_liquidity_usd"] > 3_500_000.0
    assert summary["veriflow_liquidity_preserved_pct"] > 70.0
    assert summary["total_herding_intents_blocked"] == 750

    parquet_path = EXPORT_DIR / "fact_herding_simulation.parquet"
    csv_path = EXPORT_DIR / "fact_herding_simulation.csv"
    assert parquet_path.exists()
    assert csv_path.exists()

    sim_df = pd.read_parquet(parquet_path)
    assert len(sim_df) == 20
