from config import MACRO_ENGINE_DIR
from src.macro_gate import _load_macro_regimes_from_cache, _load_macro_regimes_from_engine
from src.policy_bundle import POLICY_BUNDLE

CRISIS_WINDOWS = {
    "covid_2020": {
        "name": "March 2020 COVID Market Crash",
        "start": "2020-02-03",
        "end": "2020-04-30",
    },
    "svb_2023": {
        "name": "March 2023 SVB Banking Crisis",
        "start": "2023-02-01",
        "end": "2023-04-30",
    },
    "carry_2024": {
        "name": "August 2024 Volatility Spike",
        "start": "2024-07-01",
        "end": "2024-09-15",
    },
}


def _load_historical_regimes():
    try:
        return _load_macro_regimes_from_engine(MACRO_ENGINE_DIR)
    except Exception:
        return _load_macro_regimes_from_cache(MACRO_ENGINE_DIR, allow_bundled=True)


def _compute_continuous_cap(vix: float, spread_10y2y: float, locked: bool) -> float:
    """Compute smooth continuous autonomous cap when unlocked, or $0 when locked."""
    if locked:
        return 0.0

    base_cap = float(POLICY_BUNDLE["base_transfer_limit_usd"])
    if vix <= 15.0:
        cap = base_cap
    else:
        # Linearly taper from 100% at VIX 15 down to 25% as VIX approaches lock threshold 25
        ratio = max(0.0, min(1.0, (vix - 15.0) / (25.0 - 15.0)))
        cap = base_cap * (1.0 - 0.75 * ratio)

    if spread_10y2y < 0:
        cap *= 0.65

    return round(max(0.0, cap), 2)


def run_historical_crisis_replay(
    crisis_id: str = "svb_2023",
    initial_pool_usd: float = 5_000_000.0,
    vix_lock_threshold: float | None = None,
) -> dict:
    """Replay real lagged FRED macro series across a historical crisis with hysteresis."""
    if crisis_id not in CRISIS_WINDOWS:
        raise ValueError(f"Unknown crisis_id '{crisis_id}'. Valid: {list(CRISIS_WINDOWS)}")

    meta = CRISIS_WINDOWS[crisis_id]
    regimes = _load_historical_regimes()
    window_df = regimes.loc[meta["start"]:meta["end"]].copy()
    if window_df.empty:
        raise ValueError(f"No macro observations found for window {crisis_id}.")

    vix_lock = (
        round(max(15.0, min(50.0, float(vix_lock_threshold))), 2)
        if vix_lock_threshold is not None
        else float(POLICY_BUNDLE["vix_lock_threshold"])
    )
    vix_elevated = min(float(POLICY_BUNDLE["vix_elevated_threshold"]), max(12.0, vix_lock - 2.0))
    vix_release = min(float(POLICY_BUNDLE["hysteresis_release_vix"]), max(13.0, vix_lock - 1.0))
    cooldown_target = int(POLICY_BUNDLE["hysteresis_cooldown_days"])

    static_cash = float(initial_pool_usd)
    veriflow_cash = float(initial_pool_usd)

    locked = False
    calm_streak = 0
    lock_trigger_date: str | None = None
    days_locked = 0
    series: list[dict] = []

    for dt, row in window_df.iterrows():
        date_str = dt.strftime("%Y-%m-%d")
        vix = float(row["VIX"])
        spread = float(row["Yield_Curve_10Y2Y"])

        # Hysteresis lock / unlock state machine
        should_lock = vix >= vix_lock or (spread < 0 and vix > vix_elevated)
        if not locked and should_lock:
            locked = True
            calm_streak = 0
            if lock_trigger_date is None:
                lock_trigger_date = date_str
        elif locked:
            if vix < vix_release and not (spread < 0 and vix > vix_elevated):
                calm_streak += 1
                if calm_streak >= cooldown_target:
                    locked = False
                    calm_streak = 0
            else:
                calm_streak = 0

        if locked:
            days_locked += 1

        dynamic_cap = _compute_continuous_cap(vix, spread, locked)

        # Unguarded static bots accelerate sweeps on stressed days; VeriFlow throttles/locks
        is_panic_day = vix >= vix_elevated or should_lock
        static_outflow = 250_000.0 if is_panic_day else 20_000.0
        if locked:
            veriflow_outflow = 0.0
        elif is_panic_day:
            veriflow_outflow = min(25_000.0, dynamic_cap * 0.25)
        else:
            veriflow_outflow = 20_000.0

        static_cash = max(0.0, static_cash - static_outflow)
        veriflow_cash = max(0.0, veriflow_cash - veriflow_outflow)

        series.append(
            {
                "date": date_str,
                "vix": round(vix, 2),
                "spread_10y2y": round(spread, 2),
                "locked": locked,
                "dynamic_cap_usd": dynamic_cap,
                "static_cash_usd": round(static_cash, 2),
                "veriflow_cash_usd": round(veriflow_cash, 2),
            }
        )

    cash_saved = round(veriflow_cash - static_cash, 2)
    preserved_pct = (
        round((veriflow_cash / initial_pool_usd) * 100.0, 1)
        if initial_pool_usd > 0
        else 0.0
    )

    return {
        "crisis_id": crisis_id,
        "crisis_name": meta["name"],
        "start_date": meta["start"],
        "end_date": meta["end"],
        "peak_vix": round(float(window_df["VIX"].max()), 2),
        "min_spread_10y2y": round(float(window_df["Yield_Curve_10Y2Y"].min()), 2),
        "lock_trigger_date": lock_trigger_date,
        "days_locked": days_locked,
        "vix_lock_threshold": vix_lock,
        "static_final_cash_usd": round(static_cash, 2),
        "veriflow_final_cash_usd": round(veriflow_cash, 2),
        "cash_saved_usd": cash_saved,
        "veriflow_preserved_pct": preserved_pct,
        "series": series,
    }
