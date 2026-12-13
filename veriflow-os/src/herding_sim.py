import functools
from pathlib import Path

import pandas as pd

from config import EXPORT_DIR
from src.ledger_generator import DB_PATH, build_synthetic_ledger
from src.macro_gate import SystemRiskState
import src.policy_gate as policy_gate
from src.policy_gate import TransferIntent, evaluate_autonomous_transfer


def run_herding_stress_simulation(
    num_agents: int = 50,
    steps: int = 20,
    initial_pool_usd: float = 5_000_000.0,
) -> dict:
    """Simulate a correlated 50-agent macro flash shock comparing static caps vs. VeriFlow."""
    if not DB_PATH.exists():
        build_synthetic_ledger(seed=42)

    export_dir = Path(EXPORT_DIR)
    export_dir.mkdir(parents=True, exist_ok=True)

    normal_state = SystemRiskState(
        as_of_date="2026-12-04",
        yield_regime="Normal",
        vol_regime="Calm",
        yield_spread_10y2y=0.25,
        vix=16.5,
        circuit_breaker_state="NORMAL",
        max_autonomous_transfer_usd=250_000.0,
        source="herding_sim_normal",
    )
    shock_state = SystemRiskState(
        as_of_date="2026-12-05",
        yield_regime="Inverted",
        vol_regime="High_Vol",
        yield_spread_10y2y=-0.45,
        vix=34.0,
        circuit_breaker_state="CIRCUIT_BREAKER",
        max_autonomous_transfer_usd=0.0,
        source="herding_sim_flash_shock",
    )

    static_pool = float(initial_pool_usd)
    veriflow_pool = float(initial_pool_usd)
    total_herding_intents_blocked = 0
    rows: list[dict[str, object]] = []

    orig_verify = policy_gate.verify_counterparty_topology
    policy_gate.verify_counterparty_topology = functools.lru_cache(maxsize=64)(orig_verify)
    try:
        for step in range(steps):
            if step < 5:
                current_state = normal_state
                active_agents = max(1, num_agents // 5)
                amount_usd = 15_000.0
                reason = "Baseline treasury liquidity sweep"
            else:
                current_state = shock_state
                active_agents = num_agents
                amount_usd = 150_000.0
                reason = "Automated defensive liquidity sweep"

            static_approved_count = 0
            veriflow_blocked_count = 0

            for agent_idx in range(active_agents):
                intent = TransferIntent(
                    intent_id=f"HERD-S{step:02d}-A{agent_idx:02d}",
                    agent_id=f"treasury-agent-{agent_idx:02d}",
                    sender_id="ENT_001",
                    receiver_id="ENT_000",
                    amount_usd=amount_usd,
                    currency="USD",
                    stated_reason=reason,
                )

                if amount_usd <= 250_000.0 and static_pool > 0.0:
                    static_pool = max(0.0, static_pool - amount_usd)
                    static_approved_count += 1

                decision = evaluate_autonomous_transfer(intent, macro_override=current_state)
                if decision.decision == "APPROVE":
                    if veriflow_pool > 0.0:
                        veriflow_pool = max(0.0, veriflow_pool - amount_usd)
                else:
                    veriflow_blocked_count += 1
                    total_herding_intents_blocked += 1

            rows.append(
                {
                    "step": step,
                    "macro_state": current_state.circuit_breaker_state,
                    "vix": current_state.vix,
                    "static_liquidity_usd": static_pool,
                    "veriflow_liquidity_usd": veriflow_pool,
                    "static_approved_count": static_approved_count,
                    "veriflow_blocked_count": veriflow_blocked_count,
                }
            )
    finally:
        policy_gate.verify_counterparty_topology = orig_verify

    sim_df = pd.DataFrame(rows)
    try:
        sim_df.to_parquet(export_dir / "fact_herding_simulation.parquet", index=False)
    except ImportError:
        pass
    sim_df.to_csv(export_dir / "fact_herding_simulation.csv", index=False)

    preserved_pct = (
        round((veriflow_pool / initial_pool_usd) * 100.0, 2)
        if initial_pool_usd > 0
        else 0.0
    )

    return {
        "num_agents": num_agents,
        "steps": steps,
        "initial_pool_usd": float(initial_pool_usd),
        "static_final_liquidity_usd": float(static_pool),
        "static_liquidity_exhausted": static_pool == 0.0,
        "veriflow_final_liquidity_usd": float(veriflow_pool),
        "veriflow_liquidity_preserved_pct": float(preserved_pct),
        "total_herding_intents_blocked": int(total_herding_intents_blocked),
    }
