from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from config import DB_DIR

DB_PATH = DB_DIR / "veriflow.duckdb"


JURISDICTIONS = ["US", "UK", "DE", "SG", "CH", "KY", "BVI", "LU", "HK", "NL"]
CURRENCIES = ["USD", "EUR", "GBP", "SGD", "CHF"]


def build_synthetic_ledger(seed: int = 42) -> Path:
    """Generate deterministic DuckDB ledger with entities, ownership edges, and transactions."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    # 1. Entities: 300 deterministic entities (ENT_000 .. ENT_299)
    # Mark ENT_295..ENT_299 as sanctioned (HIGH risk), ~15% total HIGH risk (45 entities).
    n_entities = 300
    sanctioned_indices = set(range(295, 300))
    high_indices = sanctioned_indices | set(range(255, 295))  # 45 total = 15%
    medium_indices = set(range(150, 255))  # 105 = 35%

    entities_rows: list[dict[str, object]] = []
    for i in range(n_entities):
        entity_id = f"ENT_{i:03d}"
        is_sanctioned = i in sanctioned_indices
        if i in high_indices:
            risk_tier = "HIGH"
        elif i in medium_indices:
            risk_tier = "MEDIUM"
        else:
            risk_tier = "LOW"

        # Shell ring / high-risk intermediates skewed younger
        if 260 <= i <= 274:
            age_months = int(rng.integers(2, 12))
            jurisdiction = str(rng.choice(["BVI", "KY", "PA", "LU"]))
        else:
            age_months = int(rng.integers(6, 180))
            jurisdiction = str(rng.choice(JURISDICTIONS))

        entities_rows.append(
            {
                "entity_id": entity_id,
                "legal_name": f"Counterparty Holdings {i:03d} Ltd",
                "jurisdiction": jurisdiction,
                "risk_tier": risk_tier,
                "age_months": age_months,
                "is_sanctioned": is_sanctioned,
            }
        )
    entities_df = pd.DataFrame(entities_rows)

    # 2. Ownership edges: clean corporate trees (ENT_000..ENT_249) + 3 planted 3-intermediate shell rings
    ownership_rows: list[dict[str, object]] = []

    # Clean corporate trees: 40 parent companies holding 1-3 direct subsidiaries each
    for parent_idx in range(0, 40):
        n_subs = int(rng.integers(1, 4))
        for sub_offset in range(n_subs):
            child_idx = 40 + parent_idx * 3 + sub_offset
            if child_idx < 250:
                ownership_rows.append(
                    {
                        "parent_id": f"ENT_{parent_idx:03d}",
                        "child_id": f"ENT_{child_idx:03d}",
                        "ownership_pct": round(float(rng.uniform(0.51, 1.0)), 4),
                    }
                )

    # Secondary clean tier: 2-hop subsidiaries (effective stakes kept below 0.24 to stay clean)
    for mid_idx in range(40, 70):
        leaf_idx = mid_idx + 120
        if leaf_idx < 250:
            ownership_rows.append(
                {
                    "parent_id": f"ENT_{mid_idx:03d}",
                    "child_id": f"ENT_{leaf_idx:03d}",
                    "ownership_pct": round(float(rng.uniform(0.10, 0.22)), 4),
                }
            )

    # Planted 3-intermediate-entity (4-hop) shell rings with effective ownership >= 0.25
    planted_rings = [
        # Ring 1: ENT_260 -> ENT_261 -> ENT_262 -> ENT_263 -> ENT_264 (0.80*0.80*0.75*0.65 = 0.3120)
        [
            ("ENT_260", "ENT_261", 0.80),
            ("ENT_261", "ENT_262", 0.80),
            ("ENT_262", "ENT_263", 0.75),
            ("ENT_263", "ENT_264", 0.65),
        ],
        # Ring 2: ENT_265 -> ENT_266 -> ENT_267 -> ENT_268 -> ENT_269 (0.85*0.75*0.75*0.60 = 0.2869)
        [
            ("ENT_265", "ENT_266", 0.85),
            ("ENT_266", "ENT_267", 0.75),
            ("ENT_267", "ENT_268", 0.75),
            ("ENT_268", "ENT_269", 0.60),
        ],
        # Ring 3: ENT_270 -> ENT_271 -> ENT_272 -> ENT_273 -> ENT_274 (0.90*0.80*0.70*0.60 = 0.3024)
        [
            ("ENT_270", "ENT_271", 0.90),
            ("ENT_271", "ENT_272", 0.80),
            ("ENT_272", "ENT_273", 0.70),
            ("ENT_273", "ENT_274", 0.60),
        ],
    ]
    for ring in planted_rings:
        for parent_id, child_id, pct in ring:
            ownership_rows.append(
                {
                    "parent_id": parent_id,
                    "child_id": child_id,
                    "ownership_pct": pct,
                }
            )

    ownership_df = pd.DataFrame(ownership_rows)

    # 3. Transactions: 25,000 CLEAN baseline flows + planted STRUCTURING, SHELL_LAYERING, SANCTIONS_HOP
    end_dt = datetime(2026, 12, 4, 18, 0, 0)
    start_dt = end_dt - timedelta(days=90)

    n_clean = 25_000
    clean_senders = rng.integers(0, 260, size=n_clean)
    clean_offsets = rng.integers(1, 260, size=n_clean)
    clean_receivers = (clean_senders + clean_offsets) % 260
    clean_secs = rng.integers(0, 90 * 86400, size=n_clean)
    clean_amounts = np.round(rng.lognormal(mean=9.5, sigma=1.1, size=n_clean), 2)
    clean_currencies = rng.choice(CURRENCIES, size=n_clean, p=[0.65, 0.15, 0.10, 0.05, 0.05])

    tx_rows: list[dict[str, object]] = []
    for idx in range(n_clean):
        tx_rows.append(
            {
                "tx_id": f"TX_{idx:06d}",
                "timestamp": start_dt + timedelta(seconds=int(clean_secs[idx])),
                "sender_id": f"ENT_{int(clean_senders[idx]):03d}",
                "receiver_id": f"ENT_{int(clean_receivers[idx]):03d}",
                "amount_usd": float(clean_amounts[idx]),
                "currency": str(clean_currencies[idx]),
                "typology_label": "CLEAN",
            }
        )

    next_tx_idx = n_clean

    # Planted STRUCTURING clusters (5 transfers in $8,500-$9,900 within 24h)
    structuring_senders = ["ENT_264", "ENT_275", "ENT_276", "ENT_277", "ENT_278"]
    struct_base = datetime(2026, 12, 3, 9, 0, 0)
    for s_idx, sender in enumerate(structuring_senders):
        for burst in range(5):
            tx_rows.append(
                {
                    "tx_id": f"TX_{next_tx_idx:06d}",
                    "timestamp": struct_base + timedelta(hours=burst * 3, minutes=s_idx * 7),
                    "sender_id": sender,
                    "receiver_id": f"ENT_{250 + (burst % 5):03d}",
                    "amount_usd": round(float(rng.uniform(8600.0, 9850.0)), 2),
                    "currency": "USD",
                    "typology_label": "STRUCTURING",
                }
            )
            next_tx_idx += 1

    # Planted SHELL_LAYERING flows across the 3 planted 3-hop ownership rings
    layer_base = datetime(2026, 12, 1, 10, 0, 0)
    for r_idx, ring in enumerate(planted_rings):
        amount = 185_000.0 + r_idx * 25_000.0
        for hop_idx, (parent_id, child_id, _) in enumerate(ring):
            tx_rows.append(
                {
                    "tx_id": f"TX_{next_tx_idx:06d}",
                    "timestamp": layer_base + timedelta(days=r_idx, minutes=hop_idx * 18),
                    "sender_id": parent_id,
                    "receiver_id": child_id,
                    "amount_usd": round(amount * (0.98 ** hop_idx), 2),
                    "currency": "USD",
                    "typology_label": "SHELL_LAYERING",
                }
            )
            next_tx_idx += 1

    # Planted SANCTIONS_HOP 2-hop routing into sanctioned entities (ENT_295..ENT_299)
    sanc_base = datetime(2026, 12, 2, 14, 0, 0)
    for k in range(5):
        origin = f"ENT_{280 + k:03d}"
        mule = f"ENT_{285 + k:03d}"
        sanctioned = f"ENT_{295 + k:03d}"
        tx_rows.append(
            {
                "tx_id": f"TX_{next_tx_idx:06d}",
                "timestamp": sanc_base + timedelta(hours=k),
                "sender_id": origin,
                "receiver_id": mule,
                "amount_usd": 145_000.0 + k * 10_000.0,
                "currency": "USD",
                "typology_label": "SANCTIONS_HOP",
            }
        )
        next_tx_idx += 1
        tx_rows.append(
            {
                "tx_id": f"TX_{next_tx_idx:06d}",
                "timestamp": sanc_base + timedelta(hours=k, minutes=25),
                "sender_id": mule,
                "receiver_id": sanctioned,
                "amount_usd": 143_500.0 + k * 10_000.0,
                "currency": "USD",
                "typology_label": "SANCTIONS_HOP",
            }
        )
        next_tx_idx += 1

    transactions_df = pd.DataFrame(tx_rows)

    conn = duckdb.connect(str(DB_PATH))
    try:
        conn.register("entities_src", entities_df)
        conn.execute(
            """
            CREATE OR REPLACE TABLE entities AS
            SELECT
                CAST(entity_id AS VARCHAR) AS entity_id,
                CAST(legal_name AS VARCHAR) AS legal_name,
                CAST(jurisdiction AS VARCHAR) AS jurisdiction,
                CAST(risk_tier AS VARCHAR) AS risk_tier,
                CAST(age_months AS INT) AS age_months,
                CAST(is_sanctioned AS BOOLEAN) AS is_sanctioned
            FROM entities_src
            """
        )

        conn.register("ownership_src", ownership_df)
        conn.execute(
            """
            CREATE OR REPLACE TABLE ownership_edges AS
            SELECT
                CAST(parent_id AS VARCHAR) AS parent_id,
                CAST(child_id AS VARCHAR) AS child_id,
                CAST(ownership_pct AS DOUBLE) AS ownership_pct
            FROM ownership_src
            """
        )

        conn.register("transactions_src", transactions_df)
        conn.execute(
            """
            CREATE OR REPLACE TABLE transactions AS
            SELECT
                CAST(tx_id AS VARCHAR) AS tx_id,
                CAST(timestamp AS TIMESTAMP) AS timestamp,
                CAST(sender_id AS VARCHAR) AS sender_id,
                CAST(receiver_id AS VARCHAR) AS receiver_id,
                CAST(amount_usd AS DOUBLE) AS amount_usd,
                CAST(currency AS VARCHAR) AS currency,
                CAST(typology_label AS VARCHAR) AS typology_label
            FROM transactions_src
            """
        )
    finally:
        conn.close()

    return DB_PATH
