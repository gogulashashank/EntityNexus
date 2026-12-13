from datetime import date
import importlib.util
from pathlib import Path
import sys
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from config import BASE_TRANSFER_LIMIT_USD, DATA_DIR, IS_VERCEL, MACRO_ENGINE_DIR


class SystemRiskState(BaseModel):
    as_of_date: str
    yield_regime: Literal["Normal", "Inverted"]
    vol_regime: Literal["Calm", "High_Vol"]
    yield_spread_10y2y: float
    vix: float
    circuit_breaker_state: Literal["NORMAL", "ELEVATED", "CIRCUIT_BREAKER"]
    max_autonomous_transfer_usd: float
    source: str


def evaluate_risk_state(
    as_of_date: str,
    yield_spread_10y2y: float,
    vix: float,
    source: str,
    yield_regime: Literal["Normal", "Inverted"] | None = None,
    vol_regime: Literal["Calm", "High_Vol"] | None = None,
) -> SystemRiskState:
    """Apply deterministic macro circuit-breaker rules to build SystemRiskState."""
    resolved_yield: Literal["Normal", "Inverted"] = (
        yield_regime
        if yield_regime is not None
        else ("Inverted" if yield_spread_10y2y < 0 else "Normal")
    )
    resolved_vol: Literal["Calm", "High_Vol"] = (
        vol_regime
        if vol_regime is not None
        else ("High_Vol" if vix > 20 else "Calm")
    )

    if resolved_yield == "Inverted" and resolved_vol == "High_Vol":
        cb_state: Literal["NORMAL", "ELEVATED", "CIRCUIT_BREAKER"] = "CIRCUIT_BREAKER"
        max_limit = 0.0
    elif resolved_yield == "Inverted" or resolved_vol == "High_Vol":
        cb_state = "ELEVATED"
        max_limit = BASE_TRANSFER_LIMIT_USD * 0.25
    else:
        cb_state = "NORMAL"
        max_limit = BASE_TRANSFER_LIMIT_USD

    return SystemRiskState(
        as_of_date=as_of_date,
        yield_regime=resolved_yield,
        vol_regime=resolved_vol,
        yield_spread_10y2y=float(yield_spread_10y2y),
        vix=float(vix),
        circuit_breaker_state=cb_state,
        max_autonomous_transfer_usd=float(max_limit),
        source=source,
    )


def _load_macro_regimes_from_engine(macro_dir: Path) -> pd.DataFrame:
    """Import macro-risk-engine fred_client cleanly without colliding on sys.modules."""
    cfg_path = macro_dir / "config.py"
    client_path = macro_dir / "src" / "fred_client.py"
    if not cfg_path.exists() or not client_path.exists():
        raise FileNotFoundError(f"Missing macro engine modules under {macro_dir}")

    cfg_spec = importlib.util.spec_from_file_location("_macro_engine_config", cfg_path)
    client_spec = importlib.util.spec_from_file_location("_macro_engine_fred_client", client_path)
    if cfg_spec is None or cfg_spec.loader is None or client_spec is None or client_spec.loader is None:
        raise ImportError("Unable to create module specs for macro-risk-engine")

    cfg_mod = importlib.util.module_from_spec(cfg_spec)
    client_mod = importlib.util.module_from_spec(client_spec)

    prev_config = sys.modules.get("config")
    try:
        cfg_spec.loader.exec_module(cfg_mod)
        sys.modules["config"] = cfg_mod
        client_spec.loader.exec_module(client_mod)
    finally:
        if prev_config is not None:
            sys.modules["config"] = prev_config
        else:
            sys.modules.pop("config", None)

    return client_mod.get_macro_regimes(use_cache=True)


def _load_macro_regimes_from_cache(
    macro_dir: Path,
    allow_bundled: bool = IS_VERCEL,
) -> pd.DataFrame:
    """Deterministic fallback reading cached fred_raw.csv directly."""
    raw_path = macro_dir / "data" / "fred_raw.csv"
    if not raw_path.exists() and allow_bundled:
        raw_path = DATA_DIR / "fred_raw.csv"
    if not raw_path.exists():
        raise FileNotFoundError(f"Cached FRED CSV not found at {raw_path}")

    raw_df = pd.read_csv(raw_path, index_col=0, parse_dates=True)
    df = raw_df.ffill().resample("B").ffill()
    df["Yield_Regime"] = np.where(df["Yield_Curve_10Y2Y"] < 0, "Inverted", "Normal")
    df["Vol_Regime"] = np.where(df["VIX"] > 20, "High_Vol", "Calm")
    return df.shift(1).dropna()


def _extract_latest_state(regimes_df: pd.DataFrame, source: str) -> SystemRiskState:
    if regimes_df.empty:
        raise ValueError("Macro regimes DataFrame is empty")

    latest = regimes_df.iloc[-1]
    latest_idx = regimes_df.index[-1]
    as_of_date = (
        latest_idx.strftime("%Y-%m-%d")
        if hasattr(latest_idx, "strftime")
        else str(latest_idx)
    )
    return evaluate_risk_state(
        as_of_date=as_of_date,
        yield_spread_10y2y=float(latest["Yield_Curve_10Y2Y"]),
        vix=float(latest["VIX"]),
        yield_regime=str(latest["Yield_Regime"]),
        vol_regime=str(latest["Vol_Regime"]),
        source=source,
    )


def get_system_risk_state() -> SystemRiskState:
    """Fetch latest macro risk regime from macro-risk-engine with deterministic fallbacks."""
    try:
        regimes_df = _load_macro_regimes_from_engine(MACRO_ENGINE_DIR)
        return _extract_latest_state(regimes_df, source="macro_risk_engine.fred_client")
    except Exception:
        pass

    try:
        regimes_df = _load_macro_regimes_from_cache(MACRO_ENGINE_DIR)
        return _extract_latest_state(regimes_df, source="macro_engine_cached_csv")
    except Exception:
        pass

    return evaluate_risk_state(
        as_of_date=date.today().isoformat(),
        yield_spread_10y2y=0.25,
        vix=16.5,
        source="fallback_baseline",
    )
