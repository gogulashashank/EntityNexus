from pathlib import Path

from config import BASE_TRANSFER_LIMIT_USD
import src.macro_gate as macro_gate
from src.macro_gate import SystemRiskState, evaluate_risk_state, get_system_risk_state


def test_get_system_risk_state_live() -> None:
    state = get_system_risk_state()

    assert isinstance(state, SystemRiskState)
    assert state.yield_regime in {"Normal", "Inverted"}
    assert state.vol_regime in {"Calm", "High_Vol"}
    assert state.circuit_breaker_state in {"NORMAL", "ELEVATED", "CIRCUIT_BREAKER"}
    assert state.max_autonomous_transfer_usd >= 0.0
    assert state.source == "macro_risk_engine.fred_client"


def test_circuit_breaker_rules() -> None:
    normal_state = evaluate_risk_state(
        as_of_date="2026-12-04",
        yield_spread_10y2y=0.25,
        vix=16.5,
        source="unit_test",
    )
    assert normal_state.yield_regime == "Normal"
    assert normal_state.vol_regime == "Calm"
    assert normal_state.circuit_breaker_state == "NORMAL"
    assert normal_state.max_autonomous_transfer_usd == BASE_TRANSFER_LIMIT_USD

    elevated_inverted = evaluate_risk_state(
        as_of_date="2026-12-04",
        yield_spread_10y2y=-0.35,
        vix=16.5,
        source="unit_test",
    )
    assert elevated_inverted.yield_regime == "Inverted"
    assert elevated_inverted.vol_regime == "Calm"
    assert elevated_inverted.circuit_breaker_state == "ELEVATED"
    assert elevated_inverted.max_autonomous_transfer_usd == BASE_TRANSFER_LIMIT_USD * 0.25

    elevated_high_vol = evaluate_risk_state(
        as_of_date="2026-12-04",
        yield_spread_10y2y=0.40,
        vix=25.0,
        source="unit_test",
    )
    assert elevated_high_vol.yield_regime == "Normal"
    assert elevated_high_vol.vol_regime == "High_Vol"
    assert elevated_high_vol.circuit_breaker_state == "ELEVATED"
    assert elevated_high_vol.max_autonomous_transfer_usd == BASE_TRANSFER_LIMIT_USD * 0.25

    breaker_state = evaluate_risk_state(
        as_of_date="2026-12-04",
        yield_spread_10y2y=-0.50,
        vix=28.0,
        source="unit_test",
    )
    assert breaker_state.yield_regime == "Inverted"
    assert breaker_state.vol_regime == "High_Vol"
    assert breaker_state.circuit_breaker_state == "CIRCUIT_BREAKER"
    assert breaker_state.max_autonomous_transfer_usd == 0.0


def test_fallback_baseline_when_macro_engine_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(macro_gate, "MACRO_ENGINE_DIR", Path("/nonexistent/macro-risk-engine"))
    state = get_system_risk_state()

    assert isinstance(state, SystemRiskState)
    assert state.source == "fallback_baseline"
    assert state.yield_spread_10y2y == 0.25
    assert state.vix == 16.5
    assert state.circuit_breaker_state == "NORMAL"
    assert state.max_autonomous_transfer_usd == BASE_TRANSFER_LIMIT_USD
