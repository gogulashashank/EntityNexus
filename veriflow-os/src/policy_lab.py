from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import random
import threading
import uuid

from config import RUNTIME_DIR
from src.db_store import DBConnection, connect_store, get_storage_status
from src.review_workbench import ConflictError, SIMULATED_ACTORS

DATASET_VERSION = "vf-supplier-batch-2026.12-v1"
DATASET_SEED = 20261211
BATCH_SIZE = 1000
DEFAULT_REVIEW_CAPACITY = 100

POLICY_A_ID = "policy_a_baseline"
POLICY_A_NAME = "Policy A — Baseline"
POLICY_A_VERSION = "VF-POL-A-2026.12-v1"

POLICY_B_ID = "policy_b_proposed"
POLICY_B_NAME = "Policy B — Proposed (+ Unverified Bank-Detail Change Hold)"
POLICY_B_VERSION = "VF-POL-B-2026.12-v1"

POLICY_LAB_DB_PATH = RUNTIME_DIR / "policy_lab.sqlite3"
SYNTHETIC_NOTICE = "Synthetic data · No money moves"

RULE_TITLES: dict[str, str] = {
    "VF-BNK-01": "Unverified Supplier Bank-Detail Change Hold",
    "VF-OWN-01": "Multi-Layer Intermediary Hold (Configurable Demo Policy)",
    "VF-BASE-LARGE-01": "Large Supplier Payment Threshold (Demo Control)",
    "VF-SCR-01": "Potential Screening Match Requires Review",
    "VF-INC-01": "Incomplete Required Verification",
}

RULE_HANDLING_MINUTES: dict[str, int] = {
    "VF-BNK-01": 12,
    "VF-OWN-01": 18,
    "VF-BASE-LARGE-01": 8,
    "VF-SCR-01": 20,
    "VF-INC-01": 15,
}

_FAILURE_CODE_BY_INDEX = (
    "account_name_mismatch",
    "contact_unreachable",
    "provider_timeout",
)

LARGE_PAYMENT_THRESHOLD_USD = 100_000.0
OWNERSHIP_HOLD_THRESHOLD_USD = 50_000.0
OWNERSHIP_HOLD_INTERMEDIARIES = 3
SENSITIVITY_FLOOR_GRID_USD: tuple[float, ...] = (
    0.0,
    5_000.0,
    10_000.0,
    15_000.0,
    25_000.0,
    35_000.0,
    50_000.0,
    75_000.0,
    100_000.0,
)

DEFAULT_POLICY_B_CONFIG: dict[str, object] = {
    "bank_change_min_amount_usd": 0.0,
    "always_hold_failed_verification": True,
    "large_payment_threshold_usd": LARGE_PAYMENT_THRESHOLD_USD,
    "ownership_min_intermediaries": OWNERSHIP_HOLD_INTERMEDIARIES,
}

VALID_DECISION_OUTCOMES: dict[str, str] = {
    "approve_sandbox": "Approve for sandbox use",
    "request_revision": "Request revision",
    "keep_baseline": "Keep the baseline",
}


def normalize_policy_b_config(config: dict | None = None) -> dict[str, object]:
    """Validate and normalize tunable thresholds for Policy B."""
    raw = dict(DEFAULT_POLICY_B_CONFIG)
    if config:
        for key in DEFAULT_POLICY_B_CONFIG:
            if key in config and config[key] is not None:
                raw[key] = config[key]

    try:
        bank_min = float(raw["bank_change_min_amount_usd"])
    except (TypeError, ValueError) as exc:
        raise ValueError("bank_change_min_amount_usd must be a numeric dollar value.") from exc
    if bank_min < 0.0 or bank_min > 250_000.0:
        raise ValueError("bank_change_min_amount_usd must be between $0 and $250,000.")

    raw_failed = raw["always_hold_failed_verification"]
    if isinstance(raw_failed, bool):
        always_hold_failed = raw_failed
    elif isinstance(raw_failed, str) and raw_failed.strip().lower() in {"true", "false", "1", "0"}:
        always_hold_failed = raw_failed.strip().lower() in {"true", "1"}
    elif isinstance(raw_failed, (int, float)) and raw_failed in (0, 1):
        always_hold_failed = bool(raw_failed)
    else:
        raise ValueError("always_hold_failed_verification must be a boolean.")

    try:
        large_min = float(raw["large_payment_threshold_usd"])
    except (TypeError, ValueError) as exc:
        raise ValueError("large_payment_threshold_usd must be a numeric dollar value.") from exc
    if large_min < 25_000.0 or large_min > 250_000.0:
        raise ValueError("large_payment_threshold_usd must be between $25,000 and $250,000.")

    try:
        min_interm = int(raw["ownership_min_intermediaries"])
    except (TypeError, ValueError) as exc:
        raise ValueError("ownership_min_intermediaries must be an integer.") from exc
    if min_interm < 2 or min_interm > 4:
        raise ValueError("ownership_min_intermediaries must be between 2 and 4.")

    return {
        "bank_change_min_amount_usd": round(bank_min, 2),
        "always_hold_failed_verification": always_hold_failed,
        "large_payment_threshold_usd": round(large_min, 2),
        "ownership_min_intermediaries": min_interm,
    }


def policy_b_descriptor(config: dict | None = None) -> dict:
    """Return dynamic Policy B version, name, and plain-English rule summary for config."""
    cfg = normalize_policy_b_config(config)
    is_tuned = cfg != DEFAULT_POLICY_B_CONFIG
    if is_tuned:
        cfg_hash = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode("utf-8")).hexdigest()[:6]
        version = f"{POLICY_B_VERSION}-tuned-{cfg_hash}"
        name = "Policy B — Proposed (Tuned Rules)"
    else:
        version = POLICY_B_VERSION
        name = POLICY_B_NAME

    bank_min = float(cfg["bank_change_min_amount_usd"])
    large_min = float(cfg["large_payment_threshold_usd"])
    min_interm = int(cfg["ownership_min_intermediaries"])
    always_failed = bool(cfg["always_hold_failed_verification"])

    if bank_min <= 0.0:
        bank_clause = "all payments where destination account changed and verification is 'not_verified' or 'verification_failed'"
    elif always_failed:
        bank_clause = (
            f"unverified bank changes >= ${bank_min:,.0f} plus all 'verification_failed' changes regardless of amount"
        )
    else:
        bank_clause = (
            f"unverified or 'verification_failed' bank changes >= ${bank_min:,.0f}"
        )

    summary = (
        f"Holds simulated payments >= ${large_min:,.0f} (VF-BASE-LARGE-01), ownership chains >= $50,000 with "
        f"{min_interm}+ intermediaries (VF-OWN-01), screening hits/failures (VF-SCR-01 / VF-INC-01), and "
        f"VF-BNK-01: {bank_clause}."
    )
    return {
        "policy_id": POLICY_B_ID,
        "policy_name": name,
        "policy_version": version,
        "is_tuned": is_tuned,
        "config": cfg,
        "summary": summary,
    }

POLICY_CATALOG: dict[str, dict] = {
    POLICY_A_ID: {
        "policy_id": POLICY_A_ID,
        "policy_name": POLICY_A_NAME,
        "policy_version": POLICY_A_VERSION,
        "summary": (
            "Holds simulated payments >= $100,000 (VF-BASE-LARGE-01), multi-layer ownership "
            "chains >= $50,000 with 3+ intermediaries (VF-OWN-01), potential screening matches "
            "(VF-SCR-01), and failed screening checks (VF-INC-01)."
        ),
    },
    POLICY_B_ID: {
        "policy_id": POLICY_B_ID,
        "policy_name": POLICY_B_NAME,
        "policy_version": POLICY_B_VERSION,
        "summary": (
            "Applies all Policy A baseline rules plus VF-BNK-01: holds payments where the "
            "supplier destination account changed and independent verification is 'not_verified' "
            "or 'verification_failed'."
        ),
    },
}

_SUPPLIER_PREFIXES = (
    "Northbridge",
    "Harborline",
    "Kestrel",
    "Alder",
    "Bramwell",
    "Calder",
    "Solstice",
    "Tamarind",
    "Waverly",
    "Pennine",
    "Redwood",
    "Cromwell",
)
_SUPPLIER_SUFFIXES = (
    "Logistics Ltd",
    "Industrial Supply Co",
    "Components GmbH",
    "Packaging Inc",
    "Facilities Partners",
    "Precision Tooling",
    "Freight Services",
    "Chemicals BV",
    "Materials Group",
    "Hardware Systems",
)
_COUNTRIES = ("US", "GB", "DE", "NL", "CA", "SG", "IE", "FR")
_STATED_REASONS = (
    "Monthly raw materials invoice settlement",
    "Quarterly logistics & warehouse services",
    "Component fabrication milestone payment",
    "IT infrastructure & managed hosting retainer",
    "Packaging supply restock order",
    "Equipment maintenance service contract",
)

_CACHED_BATCH: list[dict] | None = None
_DB_LOCK = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def _make_payment_record(
    rng: random.Random,
    *,
    index: int,
    amount_usd: float,
    intermediary_count: int,
    bank_details_changed: bool,
    bank_change_verification_status: str,
    screening_status: str,
    risk_class: str,
    scenario_tag: str,
    notes: str,
) -> dict:
    payment_id = f"PAY-{index:04d}"
    supplier_id = f"SUP-{((index * 7) % 320) + 1:04d}"
    supplier_name = (
        f"{_SUPPLIER_PREFIXES[index % len(_SUPPLIER_PREFIXES)]} "
        f"{_SUPPLIER_SUFFIXES[(index // 3) % len(_SUPPLIER_SUFFIXES)]}"
    )
    country = _COUNTRIES[index % len(_COUNTRIES)]
    prior_acct = f"SYN-{country}-{1000 + (index % 8999)}-{rng.randint(1000, 9999)}"
    dest_acct = (
        f"SYN-{country}-{2000 + (index % 7999)}-{rng.randint(1000, 9999)}"
        if bank_details_changed
        else prior_acct
    )

    day = 1 + (index % 10)
    hour = 8 + (index % 10)
    minute = (index * 7) % 60
    submitted_at = f"2026-12-{day:02d}T{hour:02d}:{minute:02d}:00+00:00"
    checked_at = f"2026-12-{day:02d}T{hour:02d}:{min(59, minute + 1):02d}:12+00:00"

    change_request_ref = (
        f"CR-2026-{4000 + ((index * 13) % 5000):04d}"
        if bank_details_changed
        else None
    )

    if not bank_details_changed:
        ver_status = "not_applicable"
        ver_detail = "Supplier destination account matches previously settled record on file."
        ver_checked_at = None
        ver_record_id = None
        ver_method = None
        ver_failure_code = None
    elif bank_change_verification_status == "verified":
        ver_status = "verified"
        ver_detail = (
            "Out-of-band callback to registered treasury contact confirmed the updated "
            "destination account."
        )
        ver_checked_at = checked_at
        ver_record_id = f"VER-2026-{10000 + ((index * 17) % 89000):05d}"
        ver_method = "treasury_callback"
        ver_failure_code = None
    elif bank_change_verification_status == "not_verified":
        ver_status = "not_verified"
        ver_detail = (
            "Destination account changed on invoice submission; independent callback or "
            "bank letter verification has not been completed yet."
        )
        ver_checked_at = None
        ver_record_id = None
        ver_method = "not_started"
        ver_failure_code = None
    elif bank_change_verification_status == "verification_failed":
        ver_status = "verification_failed"
        ver_failure_code = _FAILURE_CODE_BY_INDEX[index % len(_FAILURE_CODE_BY_INDEX)]
        ver_detail = {
            "account_name_mismatch": (
                "Independent verification check attempted but failed: bank account holder "
                "name did not match registered supplier legal name (account_name_mismatch)."
            ),
            "contact_unreachable": (
                "Independent verification check attempted but failed: registered treasury "
                "callback contact could not be reached after 3 attempts (contact_unreachable)."
            ),
            "provider_timeout": (
                "Independent verification check attempted but failed: upstream bank ownership "
                "lookup timed out before confirmation (provider_timeout)."
            ),
        }[ver_failure_code]
        ver_checked_at = checked_at
        ver_record_id = f"VER-2026-{10000 + ((index * 17) % 89000):05d}"
        ver_method = "micro_deposit_and_callback"
    else:
        raise ValueError(f"Unsupported bank_change_verification_status: {bank_change_verification_status}")

    return {
        "payment_input": {
            "payment_id": payment_id,
            "supplier_id": supplier_id,
            "supplier_name": supplier_name,
            "amount_usd": round(float(amount_usd), 2),
            "currency": "USD",
            "destination_country": country,
            "prior_destination_account": prior_acct,
            "destination_account": dest_acct,
            "bank_details_changed": bool(bank_details_changed),
            "change_request_ref": change_request_ref,
            "bank_change_verification_status": ver_status,
            "verification_record_id": ver_record_id,
            "verification_method": ver_method,
            "verification_failure_code": ver_failure_code,
            "verification_checked_at": ver_checked_at,
            "verification_detail": ver_detail,
            "intermediary_count": int(intermediary_count),
            "screening_status": screening_status,
            "stated_reason": _STATED_REASONS[index % len(_STATED_REASONS)],
            "submitted_at": submitted_at,
        },
        "eval_label": {
            "risk_class": risk_class,
            "scenario_tag": scenario_tag,
            "notes": notes,
        },
    }


def generate_supplier_payment_batch() -> list[dict]:
    """Generate and cache the deterministic 1,000-payment synthetic supplier batch."""
    global _CACHED_BATCH
    if _CACHED_BATCH is not None:
        return [
            {
                "payment_input": dict(r["payment_input"]),
                "eval_label": dict(r["eval_label"]),
            }
            for r in _CACHED_BATCH
        ]

    rng = random.Random(DATASET_SEED)
    specs: list[dict] = []

    # 1. 830 routine legitimate invoices (< $100k, unchanged bank details, < 3 intermediaries, no_match)
    for _ in range(830):
        amt = rng.randint(1200, 92000)
        interm = rng.choice((0, 0, 1, 2))
        specs.append(
            dict(
                amount_usd=amt,
                intermediary_count=interm,
                bank_details_changed=False,
                bank_change_verification_status="not_applicable",
                screening_status="no_match",
                risk_class="routine_legitimate",
                scenario_tag="routine_invoice",
                notes="Routine legitimate supplier invoice to existing account.",
            )
        )

    # 2. 42 legitimate large invoices ($100k..$185k, baseline large threshold VF-BASE-LARGE-01)
    for _ in range(42):
        amt = rng.randint(100000, 185000)
        specs.append(
            dict(
                amount_usd=amt,
                intermediary_count=rng.choice((0, 1)),
                bank_details_changed=False,
                bank_change_verification_status="not_applicable",
                screening_status="no_match",
                risk_class="routine_legitimate",
                scenario_tag="large_routine_invoice",
                notes="Large legitimate invoice held under baseline >= $100,000 threshold.",
            )
        )

    # 3. 10 legitimate screening check failures (< $100k, baseline incomplete check VF-INC-01)
    for _ in range(10):
        specs.append(
            dict(
                amount_usd=rng.randint(8500, 64000),
                intermediary_count=0,
                bank_details_changed=False,
                bank_change_verification_status="not_applicable",
                screening_status="check_failed",
                risk_class="routine_legitimate",
                scenario_tag="baseline_screening_timeout",
                notes="Screening timeout holds under both policies via VF-INC-01.",
            )
        )

    # 4. 28 legitimate independently verified bank changes (25 under $100k -> ALLOW both; 3 >= $100k -> baseline large HOLD both)
    for idx in range(28):
        amt = rng.randint(105000, 145000) if idx < 3 else rng.randint(6000, 88000)
        specs.append(
            dict(
                amount_usd=amt,
                intermediary_count=rng.choice((0, 1)),
                bank_details_changed=True,
                bank_change_verification_status="verified",
                screening_status="no_match",
                risk_class="legitimate_bank_change",
                scenario_tag="verified_bank_change_large" if idx < 3 else "verified_bank_change",
                notes=(
                    "Legitimate bank change verified out-of-band, but amount >= $100k triggers baseline large-payment hold."
                    if idx < 3
                    else "Legitimate supplier bank change verified independently; passes both Policy A and Policy B."
                ),
            )
        )

    # 5. 24 legitimate unverified / failed bank changes (< $100k, ALLOW under A, HOLD under B)
    for idx in range(24):
        is_failed = idx >= 18
        specs.append(
            dict(
                amount_usd=rng.randint(5500, 84000),
                intermediary_count=rng.choice((0, 1)),
                bank_details_changed=True,
                bank_change_verification_status="verification_failed" if is_failed else "not_verified",
                screening_status="no_match",
                risk_class="legitimate_bank_change",
                scenario_tag=(
                    "legitimate_change_verification_failed"
                    if is_failed
                    else "legitimate_change_not_verified"
                ),
                notes=(
                    "Legitimate bank change where automated verification check failed; newly held by Policy B."
                    if is_failed
                    else "Legitimate bank change awaiting out-of-band verification; newly held by Policy B."
                ),
            )
        )

    # 6a. 19 scripted high-risk payments already caught by Policy A baseline
    for idx in range(19):
        if idx < 7:
            specs.append(
                dict(
                    amount_usd=rng.randint(112000, 220000),
                    intermediary_count=2,
                    bank_details_changed=(idx % 2 == 0),
                    bank_change_verification_status="not_verified" if (idx % 2 == 0) else "not_applicable",
                    screening_status="no_match",
                    risk_class="scripted_high_risk",
                    scenario_tag="high_risk_large_baseline",
                    notes="Scripted high-risk large payment already held under baseline Policy A.",
                )
            )
        elif idx < 13:
            specs.append(
                dict(
                    amount_usd=rng.randint(55000, 94000),
                    intermediary_count=3,
                    bank_details_changed=False,
                    bank_change_verification_status="not_applicable",
                    screening_status="no_match",
                    risk_class="scripted_high_risk",
                    scenario_tag="high_risk_multi_layer_ownership",
                    notes="Scripted high-risk multi-layer intermediary payment already held under VF-OWN-01.",
                )
            )
        else:
            specs.append(
                dict(
                    amount_usd=rng.randint(15000, 78000),
                    intermediary_count=1,
                    bank_details_changed=False,
                    bank_change_verification_status="not_applicable",
                    screening_status="potential_match",
                    risk_class="scripted_high_risk",
                    scenario_tag="high_risk_screening_alias",
                    notes="Scripted high-risk alias match already held under VF-SCR-01.",
                )
            )

    # 6b. 18 scripted high-risk bank-redirect cases MISSED by Policy A, NEWLY HELD by Policy B
    for idx in range(18):
        is_failed = idx >= 12
        specs.append(
            dict(
                amount_usd=rng.randint(18000, 96000),
                intermediary_count=rng.choice((0, 1, 2)),
                bank_details_changed=True,
                bank_change_verification_status="verification_failed" if is_failed else "not_verified",
                screening_status="no_match",
                risk_class="scripted_high_risk",
                scenario_tag=(
                    "scripted_bec_verification_failed"
                    if is_failed
                    else "scripted_bec_not_verified"
                ),
                notes=(
                    "Scripted unauthorized bank-redirect case where verification failed; missed by Policy A, held by Policy B."
                    if is_failed
                    else "Scripted unauthorized bank-redirect case without verification; missed by Policy A, held by Policy B."
                ),
            )
        )

    # 6c. 29 scripted high-risk cases with unchanged destination & no baseline trigger -> STILL ALLOWED under both A & B
    for _ in range(29):
        specs.append(
            dict(
                amount_usd=rng.randint(4500, 48000),
                intermediary_count=rng.choice((1, 2)),
                bank_details_changed=False,
                bank_change_verification_status="not_applicable",
                screening_status="no_match",
                risk_class="scripted_high_risk",
                scenario_tag="high_risk_no_bank_change",
                notes="Scripted high-risk pattern not involving a destination change or baseline trigger; allowed under both policies.",
            )
        )

    assert len(specs) == BATCH_SIZE, f"Expected {BATCH_SIZE} specs, got {len(specs)}"

    # Deterministically shuffle so scenario types are distributed realistically across PAY-0001..PAY-1000
    rng.shuffle(specs)
    batch = [
        _make_payment_record(rng, index=idx + 1, **spec)
        for idx, spec in enumerate(specs)
    ]
    _CACHED_BATCH = batch
    return [
        {
            "payment_input": dict(r["payment_input"]),
            "eval_label": dict(r["eval_label"]),
        }
        for r in _CACHED_BATCH
    ]


def evaluate_payment(
    payment_input: dict,
    policy_id: str,
    policy_b_config: dict | None = None,
) -> dict:
    """Single shared deterministic evaluator used for both 1,000-payment replay and case drill-down.

    IMPORTANT: Reads ONLY fields from ``payment_input``; synthetic ``eval_label`` tags are never inspected here.
    """
    if policy_id not in POLICY_CATALOG:
        raise ValueError(f"Unknown policy_id '{policy_id}'.")

    if policy_id == POLICY_B_ID:
        policy_meta = policy_b_descriptor(policy_b_config)
        cfg = policy_meta["config"]
        large_threshold = float(cfg["large_payment_threshold_usd"])
        min_intermediaries = int(cfg["ownership_min_intermediaries"])
        bank_min_amount = float(cfg["bank_change_min_amount_usd"])
        always_hold_failed = bool(cfg["always_hold_failed_verification"])
    else:
        policy_meta = POLICY_CATALOG[policy_id]
        cfg = dict(DEFAULT_POLICY_B_CONFIG)
        large_threshold = LARGE_PAYMENT_THRESHOLD_USD
        min_intermediaries = OWNERSHIP_HOLD_INTERMEDIARIES
        bank_min_amount = 0.0
        always_hold_failed = True

    amount = float(payment_input["amount_usd"])
    intermediary_count = int(payment_input.get("intermediary_count") or 0)
    screening_status = str(payment_input.get("screening_status") or "no_match")
    bank_changed = bool(payment_input.get("bank_details_changed"))
    bank_ver_status = str(payment_input.get("bank_change_verification_status") or "not_applicable")

    matched_rules: list[dict] = []
    evidence_used: list[dict] = []
    next_actions: list[str] = []

    # 1. Baseline / tuned large-payment threshold
    if amount >= large_threshold:
        threshold_label = (
            "tuned manual-review threshold"
            if policy_id == POLICY_B_ID and large_threshold != LARGE_PAYMENT_THRESHOLD_USD
            else "baseline manual-review demo threshold"
        )
        matched_rules.append(
            {
                "rule_id": "VF-BASE-LARGE-01",
                "title": "Large Supplier Payment Threshold (Demo Control)",
                "policy_version": policy_meta["policy_version"],
                "reason": (
                    f"Payment of ${amount:,.2f} meets or exceeds the ${large_threshold:,.0f} "
                    f"{threshold_label}."
                ),
            }
        )
        evidence_used.append(
            {
                "field": "amount_usd",
                "value": f"${amount:,.2f} USD",
                "state": "threshold_met",
                "source": "Synthetic payment instruction",
            }
        )
        next_actions.append(
            f"Verify invoice backup and confirm executive approval for >= ${large_threshold:,.0f} disbursement."
        )

    # 2. Multi-layer intermediary ownership rule VF-OWN-01
    if amount >= OWNERSHIP_HOLD_THRESHOLD_USD and intermediary_count >= min_intermediaries:
        matched_rules.append(
            {
                "rule_id": "VF-OWN-01",
                "title": "Multi-Layer Intermediary Hold (Configurable Demo Policy)",
                "policy_version": policy_meta["policy_version"],
                "reason": (
                    f"Payment of ${amount:,.2f} is >= $50,000 and ownership record shows "
                    f"{intermediary_count} intermediary companies (threshold: {min_intermediaries}+)."
                ),
            }
        )
        evidence_used.append(
            {
                "field": "intermediary_count",
                "value": f"{intermediary_count} intermediary companies",
                "state": "multi_layer_chain",
                "source": "Synthetic supplier ownership fixture",
            }
        )
        next_actions.append(
            "Inspect supplier corporate hierarchy and beneficial ownership documentation."
        )

    # 3. Screening check status
    if screening_status == "potential_match":
        matched_rules.append(
            {
                "rule_id": "VF-SCR-01",
                "title": "Potential Screening Match Requires Review",
                "policy_version": policy_meta["policy_version"],
                "reason": "Demo screening returned a potential alias match requiring analyst disposition.",
            }
        )
        evidence_used.append(
            {
                "field": "screening_status",
                "value": "potential_match",
                "state": "potential_match",
                "source": "Demo screening fixture",
            }
        )
        next_actions.append(
            "Compare screening match attributes against supplier registration records."
        )
    elif screening_status == "check_failed":
        matched_rules.append(
            {
                "rule_id": "VF-INC-01",
                "title": "Incomplete Required Verification",
                "policy_version": policy_meta["policy_version"],
                "reason": "Screening check timed out or failed; held rather than treating incomplete check as clean.",
            }
        )
        evidence_used.append(
            {
                "field": "screening_status",
                "value": "check_failed",
                "state": "check_failed",
                "source": "Simulated screening check timeout",
            }
        )
        next_actions.append("Retry the failed screening check before allowing settlement.")
    else:
        evidence_used.append(
            {
                "field": "screening_status",
                "value": "No match in demo screening data",
                "state": "no_match",
                "source": "Demo screening fixture",
            }
        )

    # 4. Supplier bank-detail change evidence (always surfaced cleanly, enforced only by Policy B)
    if bank_changed:
        ver_label = {
            "verified": "Independently verified",
            "not_verified": "Not verified",
            "verification_failed": "Verification failed",
        }.get(bank_ver_status, bank_ver_status)
        evidence_used.append(
            {
                "field": "bank_details_changed",
                "value": f"Changed ({payment_input['prior_destination_account']} -> {payment_input['destination_account']})",
                "state": bank_ver_status,
                "label": ver_label,
                "checked_at": payment_input.get("verification_checked_at"),
                "change_request_ref": payment_input.get("change_request_ref"),
                "verification_record_id": payment_input.get("verification_record_id"),
                "verification_method": payment_input.get("verification_method"),
                "verification_failure_code": payment_input.get("verification_failure_code"),
                "detail": payment_input.get("verification_detail"),
                "source": payment_input.get("verification_source") or "Synthetic bank-change verification log",
            }
        )

        should_hold_bank_change = False
        if policy_id == POLICY_B_ID and bank_ver_status != "verified":
            if bank_ver_status == "verification_failed":
                should_hold_bank_change = always_hold_failed or amount >= bank_min_amount
            else:
                should_hold_bank_change = amount >= bank_min_amount

        if should_hold_bank_change:
            if bank_ver_status == "verification_failed":
                rule_reason = (
                    "Policy B rule VF-BNK-01 held this payment because the supplier destination account "
                    "changed and the independent verification check FAILED ('verification_failed')."
                )
                ver_next = (
                    "Verification failed: do not retry blindly — contact supplier via trusted "
                    "directory number, confirm account ownership documentation, and inspect why "
                    "the automated verification check errored or mismatched."
                )
            else:
                floor_note = (
                    f" and meets the ${bank_min_amount:,.0f} bank-change floor"
                    if bank_min_amount > 0
                    else ""
                )
                rule_reason = (
                    f"Policy B rule VF-BNK-01 held this payment because the supplier destination account "
                    f"changed{floor_note} and independent verification has NOT YET RUN ('not_verified')."
                )
                ver_next = (
                    "Not verified yet: complete an out-of-band callback or confirm a signed bank "
                    "confirmation letter with the supplier before releasing payment."
                )
            matched_rules.append(
                {
                    "rule_id": "VF-BNK-01",
                    "title": "Unverified Supplier Bank-Detail Change Hold",
                    "policy_version": policy_meta["policy_version"],
                    "reason": rule_reason,
                }
            )
            next_actions.insert(0, ver_next)
    else:
        evidence_used.append(
            {
                "field": "bank_details_changed",
                "value": "Unchanged destination account on file",
                "state": "not_applicable",
                "source": "Synthetic supplier master record",
            }
        )

    decision = "HOLD" if matched_rules else "ALLOW"
    decision_label = "Held for review" if decision == "HOLD" else "Allowed"

    if decision == "HOLD":
        reason_text = " ".join(r["reason"] for r in matched_rules)
        next_action_text = " ".join(next_actions)
    else:
        if bank_changed and bank_ver_status == "verified":
            reason_text = (
                f"Destination account changed, and independent verification status is 'verified'. "
                f"No baseline thresholds triggered under {policy_meta['policy_version']}."
            )
        elif (
            bank_changed
            and policy_id == POLICY_B_ID
            and bank_ver_status != "verified"
            and amount < bank_min_amount
        ):
            reason_text = (
                f"Destination account changed ('{bank_ver_status}'), but amount (${amount:,.2f}) is below "
                f"Policy B's configured ${bank_min_amount:,.0f} bank-change hold floor "
                f"({policy_meta['policy_version']})."
            )
        else:
            reason_text = (
                f"No hold rules triggered under {policy_meta['policy_name']} "
                f"({policy_meta['policy_version']})."
            )
        next_action_text = "No manual review required under this policy in the simulation."

    return {
        "policy_id": policy_meta["policy_id"],
        "policy_name": policy_meta["policy_name"],
        "policy_version": policy_meta["policy_version"],
        "decision": decision,
        "decision_label": decision_label,
        "matched_rules": matched_rules,
        "evidence_used": evidence_used,
        "reason": reason_text,
        "next_action": next_action_text,
    }


def _init_policy_lab_schema(conn: DBConnection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS policy_decisions (
            decision_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            dataset_version TEXT NOT NULL,
            policy_a_version TEXT NOT NULL,
            policy_b_version TEXT NOT NULL,
            outcome TEXT NOT NULL,
            outcome_label TEXT NOT NULL,
            rationale TEXT NOT NULL,
            reviewer_id TEXT NOT NULL,
            reviewer_name TEXT NOT NULL,
            review_capacity INTEGER NOT NULL,
            summary_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_policy_decisions_session
        ON policy_decisions (session_id, created_at DESC)
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sandbox_policy_state (
            session_id TEXT PRIMARY KEY,
            active_policy_id TEXT NOT NULL,
            active_policy_version TEXT NOT NULL,
            activated_by_decision_id TEXT,
            previous_policy_id TEXT,
            previous_policy_version TEXT,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL,
            note TEXT NOT NULL
        )
        """
    )


def _connect_policy_db(db_path: Path = POLICY_LAB_DB_PATH) -> DBConnection:
    return connect_store(
        default_db_path=POLICY_LAB_DB_PATH,
        db_path=db_path,
        schema_key="policy_lab",
        init_fn=_init_policy_lab_schema,
    )


def _load_active_sandbox_row(conn: DBConnection, session_id: str) -> dict:
    row = conn.fetchone(
        "SELECT * FROM sandbox_policy_state WHERE session_id = ?",
        (session_id,),
    )
    if row is None:
        meta = POLICY_CATALOG[POLICY_A_ID]
        return {
            "session_id": session_id,
            "active_policy_id": meta["policy_id"],
            "active_policy_name": meta["policy_name"],
            "active_policy_version": meta["policy_version"],
            "active_policy_b_config": dict(DEFAULT_POLICY_B_CONFIG),
            "is_tuned": False,
            "status_label": "Active in sandbox (default baseline)",
            "activated_by_decision_id": None,
            "previous_policy_id": None,
            "previous_policy_version": None,
            "can_revert": False,
            "updated_at": None,
            "updated_by": "System default",
            "note": "Subsequent sample evaluations in this sandbox session run Policy A — Baseline.",
        }
    active_id = row["active_policy_id"]
    activated_dec_id = row["activated_by_decision_id"]
    active_cfg = dict(DEFAULT_POLICY_B_CONFIG)
    if active_id == POLICY_B_ID and activated_dec_id:
        dec_row = conn.fetchone(
            "SELECT summary_json FROM policy_decisions WHERE decision_id = ? AND session_id = ?",
            (activated_dec_id, session_id),
        )
        if dec_row is not None:
            parsed_summary = json.loads(dec_row["summary_json"])
            active_cfg = normalize_policy_b_config(parsed_summary.get("policy_b_config"))

    if active_id == POLICY_B_ID:
        meta = policy_b_descriptor(active_cfg)
        is_tuned = bool(meta["is_tuned"])
    else:
        meta = POLICY_CATALOG[POLICY_A_ID]
        is_tuned = False

    return {
        "session_id": session_id,
        "active_policy_id": active_id,
        "active_policy_name": meta["policy_name"],
        "active_policy_version": row["active_policy_version"],
        "active_policy_b_config": active_cfg,
        "is_tuned": is_tuned,
        "status_label": (
            "Active in sandbox"
            if active_id == POLICY_B_ID
            else "Active in sandbox (baseline restored)"
        ),
        "activated_by_decision_id": activated_dec_id,
        "previous_policy_id": row["previous_policy_id"],
        "previous_policy_version": row["previous_policy_version"],
        "can_revert": bool(
            row["previous_policy_id"] and row["previous_policy_id"] != active_id
        ),
        "updated_at": row["updated_at"],
        "updated_by": row["updated_by"],
        "note": row["note"],
    }


def _load_decisions_list(conn: DBConnection, session_id: str) -> list[dict]:
    rows = conn.fetchall(
        """
        SELECT decision_id, session_id, dataset_version, policy_a_version, policy_b_version,
               outcome, outcome_label, rationale, reviewer_id, reviewer_name, review_capacity,
               summary_json, created_at
        FROM policy_decisions
        WHERE session_id = ?
        ORDER BY created_at DESC, decision_id DESC
        """,
        (session_id,),
    )
    out: list[dict] = []
    for r in rows:
        parsed_summary = json.loads(r["summary_json"])
        cfg = normalize_policy_b_config(parsed_summary.get("policy_b_config"))
        out.append(
            {
                "decision_id": r["decision_id"],
                "session_id": r["session_id"],
                "dataset_version": r["dataset_version"],
                "policy_a_version": r["policy_a_version"],
                "policy_b_version": r["policy_b_version"],
                "policy_b_config": cfg,
                "policy_b_is_tuned": cfg != DEFAULT_POLICY_B_CONFIG,
                "outcome": r["outcome"],
                "outcome_label": r["outcome_label"],
                "rationale": r["rationale"],
                "reviewer_id": r["reviewer_id"],
                "reviewer_name": r["reviewer_name"],
                "review_capacity": int(r["review_capacity"]),
                "comparison_counts": parsed_summary,
                "created_at": r["created_at"],
            }
        )
    return out


def _format_floor_label(amount: float) -> str:
    return "$0" if amount <= 0.0 else f"${int(round(amount / 1000.0))}k"


def compute_policy_sensitivity_frontier(
    review_capacity: int = DEFAULT_REVIEW_CAPACITY,
    policy_b_config: dict | None = None,
    batch: list[dict] | None = None,
    dataset_version: str = DATASET_VERSION,
    synthetic_notice: str = SYNTHETIC_NOTICE,
) -> dict:
    """Sweep VF-BNK-01 dollar floor across 9 operating points using the single Policy Lab evaluator."""
    cap = int(review_capacity)
    if cap < 1 or cap > 10_000:
        raise ValueError("Review capacity must be between 1 and 10,000 reviews per batch.")

    base_cfg = normalize_policy_b_config(policy_b_config)
    rows = batch if batch is not None else generate_supplier_payment_batch()
    baseline_rows = [
        (
            r["payment_input"],
            r["eval_label"],
            evaluate_payment(r["payment_input"], POLICY_A_ID)["decision"],
        )
        for r in rows
    ]
    a_held = sum(1 for _, _, dec_a in baseline_rows if dec_a == "HOLD")

    points: list[dict] = []
    for floor in SENSITIVITY_FLOOR_GRID_USD:
        point_cfg = dict(base_cfg)
        point_cfg["bank_change_min_amount_usd"] = float(floor)

        b_held = 0
        allowed_to_held = 0
        held_to_allowed = 0
        hr_newly_held = 0
        hr_still_allowed = 0
        legit_newly_held = 0

        for inp, lbl, dec_a in baseline_rows:
            dec_b = evaluate_payment(inp, POLICY_B_ID, policy_b_config=point_cfg)["decision"]
            if dec_b == "HOLD":
                b_held += 1
            if dec_a == "ALLOW" and dec_b == "HOLD":
                allowed_to_held += 1
            elif dec_a == "HOLD" and dec_b == "ALLOW":
                held_to_allowed += 1

            is_hr = lbl["risk_class"] == "scripted_high_risk"
            if is_hr and dec_a == "ALLOW":
                if dec_b == "HOLD":
                    hr_newly_held += 1
                else:
                    hr_still_allowed += 1
            elif not is_hr and dec_a == "ALLOW" and dec_b == "HOLD":
                legit_newly_held += 1

        points.append(
            {
                "bank_change_min_amount_usd": float(floor),
                "label": _format_floor_label(floor),
                "policy_a_held_count": a_held,
                "policy_b_held_count": b_held,
                "allowed_to_held": allowed_to_held,
                "held_to_allowed": held_to_allowed,
                "scripted_high_risk_newly_held": hr_newly_held,
                "scripted_high_risk_still_allowed": hr_still_allowed,
                "legitimate_newly_held": legit_newly_held,
                "capacity_delta": b_held - cap,
                "within_capacity": b_held <= cap,
                "is_current_floor": abs(float(floor) - float(base_cfg["bank_change_min_amount_usd"])) < 0.01,
            }
        )

    feasible = [p for p in points if p["within_capacity"]]
    recommended = (
        max(
            feasible,
            key=lambda p: (
                p["scripted_high_risk_newly_held"],
                -p["bank_change_min_amount_usd"],
            ),
        )
        if feasible
        else None
    )

    return {
        "dataset_version": dataset_version,
        "synthetic_notice": synthetic_notice,
        "review_capacity": cap,
        "base_policy_b_config": base_cfg,
        "points": points,
        "recommended_within_capacity": dict(recommended) if recommended is not None else None,
    }


def _compute_capacity_metrics(held_count: int, capacity: int) -> dict:
    cap = max(1, int(capacity))
    delta = held_count - cap
    if delta > 0:
        label = f"{delta} over capacity"
    elif delta < 0:
        label = f"{abs(delta)} under capacity"
    else:
        label = "At exact capacity (0 remaining)"
    return {
        "review_capacity": cap,
        "held_count": held_count,
        "delta": delta,
        "status_label": label,
        "utilization_pct": round((held_count / cap) * 100.0, 1),
    }


def _estimate_minutes_for_rules(rule_ids: list[str]) -> int:
    if not rule_ids:
        return 0
    return max(RULE_HANDLING_MINUTES.get(rid, 10) for rid in rule_ids)


def _build_case_detail_payload(
    row: dict,
    policy_b_config: dict | None,
    dataset_version: str,
    synthetic_notice: str,
) -> dict:
    desc_b = policy_b_descriptor(policy_b_config)
    cfg = desc_b["config"]
    inp = row["payment_input"]
    res_a = evaluate_payment(inp, POLICY_A_ID)
    res_b = evaluate_payment(inp, POLICY_B_ID, policy_b_config=cfg)

    if res_a["decision"] == "ALLOW" and res_b["decision"] == "HOLD":
        change_summary = "Allowed under Policy A → Held under Policy B"
    elif res_a["decision"] == "HOLD" and res_b["decision"] == "ALLOW":
        change_summary = "Held under Policy A → Allowed under Policy B"
    else:
        change_summary = f"Unchanged ({res_b['decision_label']} under both policies)"

    return {
        "dataset_version": dataset_version,
        "synthetic_notice": synthetic_notice,
        "policy_b_config": cfg,
        "policy_b_is_tuned": bool(desc_b["is_tuned"]),
        "payment": inp,
        "policy_a_result": res_a,
        "policy_b_result": res_b,
        "decision_change": {
            "changed": res_a["decision"] != res_b["decision"],
            "policy_a_decision": res_a["decision"],
            "policy_b_decision": res_b["decision"],
            "summary": change_summary,
        },
        "eval_label_reference": {
            **row["eval_label"],
            "isolation_note": (
                "Held out from policy inputs. Evaluators inspect payment fields only; "
                "synthetic benchmark tags are used solely to summarize replay coverage."
            ),
        },
    }


def _replay_batch_rows(
    batch: list[dict],
    session_id: str,
    review_capacity: int = DEFAULT_REVIEW_CAPACITY,
    policy_b_config: dict | None = None,
    db_path: Path = POLICY_LAB_DB_PATH,
    dataset_version: str = DATASET_VERSION,
    synthetic_notice: str = SYNTHETIC_NOTICE,
    is_custom_batch: bool = False,
    custom_batch_name: str | None = None,
    include_custom_case_details: bool = False,
) -> dict:
    cap = int(review_capacity)
    if cap < 1 or cap > 10_000:
        raise ValueError("Review capacity must be between 1 and 10,000 reviews per batch.")
    if not batch:
        raise ValueError("Cannot replay an empty payment batch.")

    policy_b_desc = policy_b_descriptor(policy_b_config)
    cfg = policy_b_desc["config"]
    policy_b_version = policy_b_desc["policy_version"]
    policy_b_name = policy_b_desc["policy_name"]

    total = len(batch)

    a_held = 0
    a_allowed = 0
    b_held = 0
    b_allowed = 0
    allowed_to_held = 0
    held_to_allowed = 0

    high_risk_total = 0
    high_risk_already_held = 0
    high_risk_newly_held = 0
    high_risk_newly_released = 0
    high_risk_still_allowed = 0

    legitimate_newly_held = 0
    legitimate_newly_held_not_verified = 0
    legitimate_newly_held_failed = 0
    legitimate_newly_held_other = 0
    legitimate_newly_allowed = 0

    verified_changes_total = 0
    verified_changes_allowed_both = 0
    verified_changes_held_baseline = 0

    policy_a_minutes_total = 0
    policy_b_minutes_total = 0

    rule_counts: dict[str, dict[str, int]] = {
        rid: {
            "policy_a_holds": 0,
            "policy_b_holds": 0,
            "newly_held_by_policy_b": 0,
            "newly_released_by_policy_b": 0,
        }
        for rid in RULE_TITLES
    }

    changed_payments: list[dict] = []
    reference_verified_rows: list[dict] = []
    reference_still_allowed_hr_rows: list[dict] = []
    custom_case_details: dict[str, dict] = {}

    for row in batch:
        inp = row["payment_input"]
        lbl = row["eval_label"]
        res_a = evaluate_payment(inp, POLICY_A_ID)
        res_b = evaluate_payment(inp, POLICY_B_ID, policy_b_config=cfg)

        dec_a = res_a["decision"]
        dec_b = res_b["decision"]
        rules_a = [r["rule_id"] for r in res_a["matched_rules"]]
        rules_b = [r["rule_id"] for r in res_b["matched_rules"]]

        if dec_a == "HOLD":
            a_held += 1
            policy_a_minutes_total += _estimate_minutes_for_rules(rules_a)
        else:
            a_allowed += 1

        if dec_b == "HOLD":
            b_held += 1
            policy_b_minutes_total += _estimate_minutes_for_rules(rules_b)
        else:
            b_allowed += 1

        for rid in set(rules_a) | set(rules_b):
            bucket = rule_counts.setdefault(
                rid,
                {
                    "policy_a_holds": 0,
                    "policy_b_holds": 0,
                    "newly_held_by_policy_b": 0,
                    "newly_released_by_policy_b": 0,
                },
            )
            in_a = rid in rules_a
            in_b = rid in rules_b
            if in_a:
                bucket["policy_a_holds"] += 1
            if in_b:
                bucket["policy_b_holds"] += 1
            if not in_a and in_b:
                bucket["newly_held_by_policy_b"] += 1
            elif in_a and not in_b:
                bucket["newly_released_by_policy_b"] += 1

        if dec_a == "ALLOW" and dec_b == "HOLD":
            change_type = "allowed_to_held"
            change_label = "Allowed → Held"
            allowed_to_held += 1
        elif dec_a == "HOLD" and dec_b == "ALLOW":
            change_type = "held_to_allowed"
            change_label = "Held → Allowed"
            held_to_allowed += 1
        else:
            change_type = "unchanged"
            change_label = "Unchanged"

        is_scripted_hr = lbl["risk_class"] == "scripted_high_risk"
        if is_scripted_hr:
            high_risk_total += 1
            if dec_a == "HOLD" and dec_b == "HOLD":
                high_risk_already_held += 1
            elif change_type == "allowed_to_held":
                high_risk_newly_held += 1
            elif change_type == "held_to_allowed":
                high_risk_newly_released += 1
            elif dec_a == "ALLOW" and dec_b == "ALLOW":
                high_risk_still_allowed += 1
                if len(reference_still_allowed_hr_rows) < 3:
                    reference_still_allowed_hr_rows.append(
                        {
                            "payment_id": inp["payment_id"],
                            "supplier_name": inp["supplier_name"],
                            "amount_usd": inp["amount_usd"],
                            "destination_country": inp["destination_country"],
                            "bank_details_changed": inp["bank_details_changed"],
                            "bank_change_verification_status": inp["bank_change_verification_status"],
                            "policy_a_decision": dec_a,
                            "policy_b_decision": dec_b,
                            "risk_class": lbl["risk_class"],
                            "scenario_tag": lbl["scenario_tag"],
                        }
                    )
        else:
            if change_type == "allowed_to_held":
                legitimate_newly_held += 1
                if inp["bank_change_verification_status"] == "verification_failed":
                    legitimate_newly_held_failed += 1
                elif inp["bank_change_verification_status"] == "not_verified":
                    legitimate_newly_held_not_verified += 1
                else:
                    legitimate_newly_held_other += 1
            elif change_type == "held_to_allowed":
                legitimate_newly_allowed += 1

        if inp["bank_details_changed"] and inp["bank_change_verification_status"] == "verified":
            verified_changes_total += 1
            if dec_a == "ALLOW" and dec_b == "ALLOW":
                verified_changes_allowed_both += 1
            elif dec_a == "HOLD" and dec_b == "HOLD":
                verified_changes_held_baseline += 1
            if len(reference_verified_rows) < 4:
                reference_verified_rows.append(
                    {
                        "payment_id": inp["payment_id"],
                        "supplier_name": inp["supplier_name"],
                        "amount_usd": inp["amount_usd"],
                        "destination_country": inp["destination_country"],
                        "bank_details_changed": inp["bank_details_changed"],
                        "bank_change_verification_status": inp["bank_change_verification_status"],
                        "policy_a_decision": dec_a,
                        "policy_b_decision": dec_b,
                        "matched_rules_b": rules_b,
                        "risk_class": lbl["risk_class"],
                        "scenario_tag": lbl["scenario_tag"],
                    }
                )

        if change_type != "unchanged":
            changed_payments.append(
                {
                    "payment_id": inp["payment_id"],
                    "supplier_id": inp["supplier_id"],
                    "supplier_name": inp["supplier_name"],
                    "amount_usd": inp["amount_usd"],
                    "currency": inp["currency"],
                    "destination_country": inp["destination_country"],
                    "prior_destination_account": inp["prior_destination_account"],
                    "destination_account": inp["destination_account"],
                    "bank_details_changed": inp["bank_details_changed"],
                    "change_request_ref": inp.get("change_request_ref"),
                    "bank_change_verification_status": inp["bank_change_verification_status"],
                    "verification_record_id": inp.get("verification_record_id"),
                    "verification_method": inp.get("verification_method"),
                    "verification_failure_code": inp.get("verification_failure_code"),
                    "verification_checked_at": inp.get("verification_checked_at"),
                    "change_type": change_type,
                    "change_label": change_label,
                    "policy_a_decision": dec_a,
                    "policy_b_decision": dec_b,
                    "policy_a_rules": rules_a,
                    "policy_b_rules": rules_b,
                    "policy_b_reason": res_b["reason"],
                    "risk_class": lbl["risk_class"],
                    "scenario_tag": lbl["scenario_tag"],
                }
            )
            if include_custom_case_details:
                custom_case_details[inp["payment_id"]] = _build_case_detail_payload(
                    row,
                    policy_b_config=cfg,
                    dataset_version=dataset_version,
                    synthetic_notice=synthetic_notice,
                )

    rule_attribution: list[dict] = []
    for rid, counts in rule_counts.items():
        if (
            counts["policy_a_holds"] == 0
            and counts["policy_b_holds"] == 0
            and counts["newly_held_by_policy_b"] == 0
            and counts["newly_released_by_policy_b"] == 0
        ):
            continue
        est_min = RULE_HANDLING_MINUTES.get(rid, 10)
        net_delta = counts["policy_b_holds"] - counts["policy_a_holds"]
        rule_attribution.append(
            {
                "rule_id": rid,
                "title": RULE_TITLES.get(rid, rid),
                "policy_a_holds": counts["policy_a_holds"],
                "policy_b_holds": counts["policy_b_holds"],
                "net_delta_holds": net_delta,
                "newly_held_by_policy_b": counts["newly_held_by_policy_b"],
                "newly_released_by_policy_b": counts["newly_released_by_policy_b"],
                "est_minutes_per_case": est_min,
                "net_delta_hours": round((net_delta * est_min) / 60.0, 1),
            }
        )
    rule_attribution.sort(
        key=lambda item: (
            -abs(item["net_delta_holds"]),
            -item["policy_b_holds"],
            item["rule_id"],
        )
    )

    policy_a_hours = round(policy_a_minutes_total / 60.0, 1)
    policy_b_hours = round(policy_b_minutes_total / 60.0, 1)
    ops_effort = {
        "policy_a_hours": policy_a_hours,
        "policy_b_hours": policy_b_hours,
        "incremental_hours": round(policy_b_hours - policy_a_hours, 1),
        "workload_multiplier": round(policy_b_hours / policy_a_hours, 2) if policy_a_hours > 0 else None,
        "assumption": (
            "Heuristic per-case review time using highest-effort triggered rule per held payment "
            "(VF-BNK-01: 12m, VF-OWN-01: 18m, VF-BASE-LARGE-01: 8m, VF-SCR-01: 20m, VF-INC-01: 15m); "
            "single-batch simulation estimate."
        ),
    }

    batch_descriptor = f"simulated {total:,}-payment batch" if not is_custom_batch else f"uploaded {total:,}-payment CSV batch"

    summary = {
        "batch_size": total,
        "policy_a": {
            "policy_id": POLICY_A_ID,
            "policy_name": POLICY_A_NAME,
            "policy_version": POLICY_A_VERSION,
            "held_count": a_held,
            "held_share_pct": round((a_held / total) * 100.0, 1),
            "allowed_count": a_allowed,
            "allowed_share_pct": round((a_allowed / total) * 100.0, 1),
        },
        "policy_b": {
            "policy_id": POLICY_B_ID,
            "policy_name": policy_b_name,
            "policy_version": policy_b_version,
            "held_count": b_held,
            "held_share_pct": round((b_held / total) * 100.0, 1),
            "allowed_count": b_allowed,
            "allowed_share_pct": round((b_allowed / total) * 100.0, 1),
        },
        "decision_changes": {
            "total_changed": len(changed_payments),
            "allowed_to_held": allowed_to_held,
            "held_to_allowed": held_to_allowed,
            "net_review_delta": b_held - a_held,
        },
        "scripted_high_risk": {
            "total": high_risk_total,
            "already_held_baseline": high_risk_already_held,
            "newly_held_by_policy_b": high_risk_newly_held,
            "newly_released_by_policy_b": high_risk_newly_released,
            "still_allowed_both": high_risk_still_allowed,
        },
        "legitimate_newly_held": {
            "total": legitimate_newly_held,
            "not_verified": legitimate_newly_held_not_verified,
            "verification_failed": legitimate_newly_held_failed,
            "other_rules": legitimate_newly_held_other,
        },
        "legitimate_newly_allowed": legitimate_newly_allowed,
        "verified_bank_changes": {
            "total": verified_changes_total,
            "allowed_both": verified_changes_allowed_both,
            "held_by_baseline_rules": verified_changes_held_baseline,
        },
        "workload": {
            "capacity_assumption": f"Assumes review capacity of {cap} manual reviews for this {batch_descriptor}.",
            "review_capacity": cap,
            "policy_a": _compute_capacity_metrics(a_held, cap),
            "policy_b": _compute_capacity_metrics(b_held, cap),
        },
        "rule_attribution": rule_attribution,
        "ops_effort": ops_effort,
    }

    digest = hashlib.sha256(
        json.dumps(
            {
                "dataset_version": dataset_version,
                "policy_a": POLICY_A_VERSION,
                "policy_b": policy_b_version,
                "policy_b_config": cfg,
                "changed_ids": [c["payment_id"] for c in changed_payments],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    lab_state = get_policy_lab_state(session_id, db_path=db_path)

    policies_view = {
        POLICY_A_ID: POLICY_CATALOG[POLICY_A_ID],
        POLICY_B_ID: {
            "policy_id": policy_b_desc["policy_id"],
            "policy_name": policy_b_desc["policy_name"],
            "policy_version": policy_b_desc["policy_version"],
            "summary": policy_b_desc["summary"],
        },
    }

    payload = {
        "dataset_version": dataset_version,
        "dataset_seed": None if is_custom_batch else DATASET_SEED,
        "synthetic_notice": synthetic_notice,
        "is_custom_batch": is_custom_batch,
        "custom_batch_name": custom_batch_name,
        "replay_digest_sha256": digest,
        "policy_b_config": cfg,
        "policy_b_is_tuned": bool(policy_b_desc["is_tuned"]),
        "policies": policies_view,
        "summary": summary,
        "sensitivity_frontier": compute_policy_sensitivity_frontier(
            review_capacity=cap,
            policy_b_config=cfg,
            batch=batch,
            dataset_version=dataset_version,
            synthetic_notice=synthetic_notice,
        ),
        "changed_payments": changed_payments,
        "reference_samples": {
            "verified_bank_changes": reference_verified_rows,
            "still_allowed_high_risk": reference_still_allowed_hr_rows,
        },
        "lab_state": lab_state,
    }
    if include_custom_case_details:
        payload["custom_case_details"] = custom_case_details
    return payload


def run_policy_comparison(
    session_id: str,
    review_capacity: int = DEFAULT_REVIEW_CAPACITY,
    policy_b_config: dict | None = None,
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Replay all 1,000 synthetic supplier payments under Policy A and (optionally tuned) Policy B."""
    batch = generate_supplier_payment_batch()
    return _replay_batch_rows(
        batch=batch,
        session_id=session_id,
        review_capacity=review_capacity,
        policy_b_config=policy_b_config,
        db_path=db_path,
        dataset_version=DATASET_VERSION,
        synthetic_notice=SYNTHETIC_NOTICE,
        is_custom_batch=False,
        custom_batch_name=None,
        include_custom_case_details=False,
    )


_REQUIRED_CSV_COLUMNS = (
    "payment_id",
    "supplier_name",
    "amount_usd",
    "destination_country",
    "bank_details_changed",
    "bank_change_verification_status",
)
_ALLOWED_BANK_VER_STATES = {"not_applicable", "verified", "not_verified", "verification_failed"}
_ALLOWED_SCREENING_STATES = {"no_match", "potential_match", "check_failed"}


def _parse_bool_cell(raw: str, row_num: int, column: str) -> bool:
    norm = raw.strip().lower()
    if norm in {"true", "1", "yes", "y"}:
        return True
    if norm in {"false", "0", "no", "n"}:
        return False
    raise ValueError(
        f"Row {row_num}: invalid boolean '{raw}' in '{column}'. Expected true/false or 1/0."
    )


def parse_and_validate_custom_csv(csv_text: str, max_rows: int = 2500) -> list[dict]:
    """Parse an anonymized CSV payment batch in memory without persisting row contents."""
    cleaned = (csv_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("CSV payload is empty. Upload a CSV file with a header row and at least 1 payment.")

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError("CSV header row is missing.")

    fieldnames = [f.strip() for f in reader.fieldnames if f is not None]
    missing = [col for col in _REQUIRED_CSV_COLUMNS if col not in fieldnames]
    if missing:
        raise ValueError(
            "Missing required CSV column(s): " + ", ".join(missing)
        )

    batch: list[dict] = []
    seen_ids: set[str] = set()

    for idx, raw_row in enumerate(reader, start=1):
        if idx > max_rows:
            raise ValueError(
                f"Uploaded CSV exceeds maximum of {max_rows:,} rows for in-memory replay."
            )
        row = {(k.strip() if k else ""): (v.strip() if isinstance(v, str) else "") for k, v in raw_row.items()}

        payment_id = row.get("payment_id", "")
        if not payment_id:
            raise ValueError(f"Row {idx}: 'payment_id' cannot be empty.")
        if payment_id in seen_ids:
            raise ValueError(f"Row {idx}: duplicate payment_id '{payment_id}'.")
        seen_ids.add(payment_id)

        supplier_name = row.get("supplier_name", "")
        if not supplier_name:
            raise ValueError(f"Row {idx}: 'supplier_name' cannot be empty.")

        try:
            amount_usd = round(float(row.get("amount_usd", "").replace(",", "")), 2)
        except ValueError as exc:
            raise ValueError(
                f"Row {idx}: invalid amount_usd '{row.get('amount_usd', '')}'."
            ) from exc
        if amount_usd <= 0:
            raise ValueError(f"Row {idx}: amount_usd must be positive (got {amount_usd}).")

        country = row.get("destination_country", "").upper()
        if not country:
            raise ValueError(f"Row {idx}: 'destination_country' cannot be empty.")

        bank_changed = _parse_bool_cell(row.get("bank_details_changed", ""), idx, "bank_details_changed")
        raw_ver_status = row.get("bank_change_verification_status", "").lower()
        if not bank_changed and raw_ver_status in {"", "not_applicable", "na"}:
            ver_status = "not_applicable"
        elif bank_changed and raw_ver_status in {"", "none"}:
            raise ValueError(
                f"Row {idx}: 'bank_change_verification_status' is required when bank_details_changed is true "
                "(verified, not_verified, or verification_failed)."
            )
        else:
            ver_status = raw_ver_status
        if ver_status not in _ALLOWED_BANK_VER_STATES:
            raise ValueError(
                f"Row {idx}: unsupported bank_change_verification_status '{ver_status}'. "
                f"Allowed: {sorted(_ALLOWED_BANK_VER_STATES)}."
            )

        raw_interm = row.get("intermediary_count", "0")
        try:
            interm_count = max(0, int(raw_interm or "0"))
        except ValueError as exc:
            raise ValueError(f"Row {idx}: invalid intermediary_count '{raw_interm}'.") from exc

        screening_status = (row.get("screening_status") or "no_match").lower()
        if screening_status not in _ALLOWED_SCREENING_STATES:
            raise ValueError(
                f"Row {idx}: invalid screening_status '{screening_status}'. "
                f"Allowed: {sorted(_ALLOWED_SCREENING_STATES)}."
            )

        ver_record_id = row.get("verification_record_id") or None
        ver_method = row.get("verification_method") or (
            "not_started" if ver_status == "not_verified" else ("treasury_callback" if ver_status == "verified" else None)
        )
        ver_failure_code = row.get("verification_failure_code") or (
            "verification_error" if ver_status == "verification_failed" else None
        )
        ver_checked_at = row.get("verification_checked_at") or (
            "2026-12-10T12:00:00+00:00" if ver_status in {"verified", "verification_failed"} else None
        )
        change_ref = row.get("change_request_ref") or (f"CR-CSV-{idx:04d}" if bank_changed else None)
        ver_detail = row.get("verification_detail") or {
            "not_applicable": "Uploaded CSV indicates unchanged supplier bank account.",
            "verified": "Uploaded CSV marks destination change as independently verified.",
            "not_verified": "Uploaded CSV indicates bank change without independent verification.",
            "verification_failed": (
                f"Uploaded CSV indicates verification failed ({ver_failure_code or 'unspecified'})."
            ),
        }[ver_status]

        raw_risk = (row.get("risk_class") or "unknown").lower()
        risk_class = raw_risk if raw_risk in {"routine_legitimate", "scripted_high_risk", "unknown"} else "unknown"
        scenario_tag = row.get("scenario_tag") or "uploaded_csv"

        batch.append(
            {
                "payment_input": {
                    "payment_id": payment_id,
                    "supplier_id": row.get("supplier_id") or f"CSV-SUP-{idx:04d}",
                    "supplier_name": supplier_name,
                    "amount_usd": amount_usd,
                    "currency": (row.get("currency") or "USD").upper(),
                    "destination_country": country,
                    "prior_destination_account": row.get("prior_destination_account") or f"ANON-PRIOR-{idx:04d}",
                    "destination_account": row.get("destination_account") or (
                        f"ANON-NEW-{idx:04d}" if bank_changed else f"ANON-PRIOR-{idx:04d}"
                    ),
                    "bank_details_changed": bank_changed,
                    "change_request_ref": change_ref,
                    "bank_change_verification_status": ver_status,
                    "verification_record_id": ver_record_id,
                    "verification_method": ver_method,
                    "verification_failure_code": ver_failure_code,
                    "verification_checked_at": ver_checked_at,
                    "verification_detail": ver_detail,
                    "verification_source": "Uploaded anonymized CSV batch (in-memory only)",
                    "intermediary_count": interm_count,
                    "screening_status": screening_status,
                    "stated_reason": row.get("stated_reason") or "Uploaded supplier invoice batch row",
                    "submitted_at": row.get("submitted_at") or "2026-12-10T10:00:00+00:00",
                },
                "eval_label": {
                    "risk_class": risk_class,
                    "scenario_tag": scenario_tag,
                    "notes": "Evaluated in-memory from uploaded CSV row; not persisted on server.",
                },
            }
        )

    if not batch:
        raise ValueError("Uploaded CSV header contains zero payment rows.")
    return batch


def run_custom_batch_comparison(
    session_id: str,
    csv_text: str,
    batch_name: str = "uploaded_anonymized_batch.csv",
    review_capacity: int = DEFAULT_REVIEW_CAPACITY,
    policy_b_config: dict | None = None,
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Replay an anonymized in-memory CSV batch without storing CSV row contents in the database."""
    batch = parse_and_validate_custom_csv(csv_text)
    csv_digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()[:10]
    clean_name = (batch_name or "uploaded_anonymized_batch.csv").strip()[:80]
    dataset_ver = f"custom-csv-{len(batch)}rows-{csv_digest}"
    notice = "Custom anonymized CSV · Evaluated in-memory only · No money moves"
    return _replay_batch_rows(
        batch=batch,
        session_id=session_id,
        review_capacity=review_capacity,
        policy_b_config=policy_b_config,
        db_path=db_path,
        dataset_version=dataset_ver,
        synthetic_notice=notice,
        is_custom_batch=True,
        custom_batch_name=clean_name,
        include_custom_case_details=True,
    )


def generate_csv_template(preset: str = "template") -> tuple[str, str]:
    """Return an anonymized CSV template or a 250-row Marketplace Payouts synthetic CSV sample."""
    headers = [
        "payment_id",
        "supplier_id",
        "supplier_name",
        "amount_usd",
        "currency",
        "destination_country",
        "prior_destination_account",
        "destination_account",
        "bank_details_changed",
        "change_request_ref",
        "bank_change_verification_status",
        "verification_record_id",
        "verification_method",
        "verification_failure_code",
        "verification_checked_at",
        "intermediary_count",
        "screening_status",
        "stated_reason",
        "risk_class",
        "scenario_tag",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)

    if preset == "marketplace_payouts":
        rng = random.Random(20261214)
        sellers = (
            "Pacific Craft Co", "Redwood Apparel LLC", "Vanguard Components",
            "Boreal Hardware", "Silverline Electronics", "Harbor Home Goods",
            "Oakridge Robotics", "Kestrel Fulfillment", "Solstice Packaging",
        )
        countries = ("US", "GB", "CA", "DE", "NL", "SG", "AU", "IE")
        for idx in range(1, 251):
            pid = f"MKT-{idx:04d}"
            sid = f"SELL-{100 + (idx % 95):03d}"
            sname = f"{sellers[idx % len(sellers)]} #{(idx % 9) + 1}"
            country = countries[idx % len(countries)]
            prior = f"MKT-{country}-{1000 + (idx % 8000)}-11"

            if idx <= 170:
                amt = rng.randint(1800, 62000)
                changed = False
                ver_status = "not_applicable"
                interm = rng.choice((0, 0, 1))
                scr = "no_match"
                rclass = "routine_legitimate"
                stag = "marketplace_routine_payout"
            elif idx <= 202:
                amt = rng.randint(3500, 95000)
                changed = True
                ver_status = "verified"
                interm = rng.choice((0, 1))
                scr = "no_match"
                rclass = "routine_legitimate"
                stag = "marketplace_verified_payout_change"
            elif idx <= 228:
                amt = rng.randint(2500, 145000)
                changed = True
                ver_status = "not_verified"
                interm = rng.choice((0, 1))
                scr = "no_match"
                rclass = "scripted_high_risk" if idx % 3 == 0 else "routine_legitimate"
                stag = "marketplace_unverified_payout_change"
            elif idx <= 242:
                amt = rng.randint(6000, 130000)
                changed = True
                ver_status = "verification_failed"
                interm = 1
                scr = "no_match"
                rclass = "scripted_high_risk" if idx % 2 == 0 else "routine_legitimate"
                stag = "marketplace_failed_payout_change"
            else:
                amt = rng.randint(75000, 185000)
                changed = True
                ver_status = "not_verified"
                interm = 3 if idx % 2 == 0 else 1
                scr = "no_match"
                rclass = "scripted_high_risk"
                stag = "marketplace_high_value_payout_hijack"

            dest = f"MKT-{country}-{2000 + (idx % 7000)}-88" if changed else prior
            cr = f"MKT-CR-{idx:04d}" if changed else ""
            ver_id = f"MKT-VER-{1000 + idx:04d}" if ver_status in {"verified", "verification_failed"} else ""
            ver_method = (
                "micro_deposit_and_callback"
                if ver_status == "verification_failed"
                else ("treasury_callback" if ver_status == "verified" else ("not_started" if changed else ""))
            )
            fail_code = _FAILURE_CODE_BY_INDEX[idx % len(_FAILURE_CODE_BY_INDEX)] if ver_status == "verification_failed" else ""
            checked = f"2026-12-{(1 + (idx % 10)):02d}T14:22:10+00:00" if ver_status in {"verified", "verification_failed"} else ""
            writer.writerow(
                [
                    pid, sid, sname, f"{float(amt):.2f}", "USD", country, prior, dest,
                    "true" if changed else "false", cr, ver_status, ver_id, ver_method,
                    fail_code, checked, interm, scr, "Marketplace weekly seller settlement",
                    rclass, stag,
                ]
            )
        return ("veriflow_marketplace_payouts_250.csv", buf.getvalue())

    sample_rows = [
        ("CSV-001", "SUP-901", "Northbridge Logistics Ltd", "18500.00", "USD", "GB", "ANON-GB-1001", "ANON-GB-1001", "false", "", "not_applicable", "", "", "", "", "1", "no_match", "Monthly freight settlement", "routine_legitimate", "routine_invoice"),
        ("CSV-002", "SUP-902", "Kestrel Cloud Infrastructure", "64200.00", "USD", "US", "ANON-US-2210", "ANON-US-2210", "false", "", "not_applicable", "", "", "", "", "0", "no_match", "Annual cloud hosting renewal", "routine_legitimate", "routine_invoice"),
        ("CSV-003", "SUP-903", "Harborview Packaging GmbH", "42000.00", "USD", "DE", "ANON-DE-3100", "ANON-DE-8812", "true", "CR-CSV-301", "verified", "VER-CSV-8801", "treasury_callback", "", "2026-12-10T09:14:00+00:00", "1", "no_match", "Treasury entity IBAN migration", "routine_legitimate", "verified_bank_change"),
        ("CSV-004", "SUP-904", "Solstice Media Partners", "19500.00", "USD", "CA", "ANON-CA-1140", "ANON-CA-7790", "true", "CR-CSV-302", "not_verified", "", "not_started", "", "", "0", "no_match", "Updated settlement routing", "routine_legitimate", "unverified_change_low"),
        ("CSV-005", "SUP-905", "Redwood Components Inc", "58900.00", "USD", "US", "ANON-US-4410", "ANON-US-9921", "true", "CR-CSV-303", "not_verified", "", "not_started", "", "", "1", "no_match", "Urgent bank update via email", "scripted_high_risk", "suspected_bec_change"),
        ("CSV-006", "SUP-906", "Atlas Chemical Supply", "34500.00", "USD", "NL", "ANON-NL-5001", "ANON-NL-6120", "true", "CR-CSV-304", "verification_failed", "VER-CSV-8804", "micro_deposit_and_callback", "account_name_mismatch", "2026-12-10T11:42:00+00:00", "1", "no_match", "Factory remittance bank change", "scripted_high_risk", "name_mismatch_hijack"),
        ("CSV-007", "SUP-907", "Meridian Semiconductor SA", "118000.00", "USD", "SG", "ANON-SG-7200", "ANON-SG-7200", "false", "", "not_applicable", "", "", "", "", "1", "no_match", "Q4 wafer shipment", "routine_legitimate", "large_baseline_hold"),
        ("CSV-008", "SUP-908", "Pacific Harbor Holdings", "82000.00", "USD", "CY", "ANON-CY-1900", "ANON-CY-1900", "false", "", "not_applicable", "", "", "", "", "3", "no_match", "Regional holding advisory fee", "scripted_high_risk", "complex_ownership_baseline"),
        ("CSV-009", "SUP-909", "Caledon Freight Systems", "7400.00", "USD", "GB", "ANON-GB-3320", "ANON-GB-9910", "true", "CR-CSV-305", "not_verified", "", "not_started", "", "", "0", "no_match", "Branch routing update", "routine_legitimate", "small_bank_change"),
        ("CSV-010", "SUP-910", "Boreal Medical Devices", "28400.00", "USD", "IE", "ANON-IE-4012", "ANON-IE-5530", "true", "CR-CSV-306", "verification_failed", "VER-CSV-8809", "micro_deposit_and_callback", "contact_unreachable", "2026-12-10T15:05:00+00:00", "1", "no_match", "Supplier portal bank update", "routine_legitimate", "unreachable_callback"),
        ("CSV-011", "SUP-911", "Oakridge Precision Tools", "14500.00", "USD", "US", "ANON-US-6712", "ANON-US-6712", "false", "", "not_applicable", "", "", "", "", "0", "no_match", "Standard tooling invoice", "routine_legitimate", "routine_invoice"),
        ("CSV-012", "SUP-912", "Vanguard Industrial Ltd", "92000.00", "USD", "AE", "ANON-AE-8100", "ANON-AE-9941", "true", "CR-CSV-307", "verified", "VER-CSV-8812", "treasury_callback", "", "2026-12-10T16:30:00+00:00", "1", "no_match", "Verified regional treasury sweep", "routine_legitimate", "verified_large_change"),
    ]
    for row in sample_rows:
        writer.writerow(row)
    return ("veriflow_anonymized_template.csv", buf.getvalue())


def get_payment_case_comparison(
    payment_id: str,
    policy_b_config: dict | None = None,
) -> dict:
    """Explain one batch payment side-by-side under Policy A and (optionally tuned) Policy B."""
    batch = generate_supplier_payment_batch()
    match = next(
        (r for r in batch if r["payment_input"]["payment_id"] == payment_id),
        None,
    )
    if match is None:
        raise KeyError(f"Payment '{payment_id}' not found in dataset {DATASET_VERSION}.")

    return _build_case_detail_payload(
        match,
        policy_b_config=policy_b_config,
        dataset_version=DATASET_VERSION,
        synthetic_notice=SYNTHETIC_NOTICE,
    )


def get_policy_lab_state(
    session_id: str,
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    with _DB_LOCK:
        conn = _connect_policy_db(db_path)
        try:
            active_policy = _load_active_sandbox_row(conn, session_id)
            decisions = _load_decisions_list(conn, session_id)
            return {
                "active_sandbox_policy": active_policy,
                "decision_history": decisions,
                "actors": SIMULATED_ACTORS,
                "storage": get_storage_status(),
                "future_capability_note": (
                    "Fixed-batch replay shown here runs offline against 1,000 synthetic records. "
                    "Shadow mode is a separate future capability that would evaluate a candidate "
                    "policy against live incoming payment events without affecting the actual settlement decision."
                ),
            }
        finally:
            conn.close()


def record_policy_decision(
    session_id: str,
    outcome: str,
    rationale: str,
    reviewer_id: str = "approver_david",
    review_capacity: int = DEFAULT_REVIEW_CAPACITY,
    policy_b_config: dict | None = None,
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Persist a policy decision (including any tuned Policy B config) without auto-activating."""
    normalized_outcome = (outcome or "").strip().lower()
    if normalized_outcome not in VALID_DECISION_OUTCOMES:
        raise ValueError(
            f"Unsupported policy decision outcome '{outcome}'. Valid: {list(VALID_DECISION_OUTCOMES)}"
        )
    cleaned_rationale = (rationale or "").strip()
    if not cleaned_rationale:
        raise ValueError("A short rationale is required before recording a policy decision.")
    if reviewer_id not in SIMULATED_ACTORS:
        raise ValueError(f"Unknown simulated reviewer '{reviewer_id}'.")

    # Compute exact replay metrics from the deterministic evaluator at decision time
    replay = run_policy_comparison(
        session_id,
        review_capacity=review_capacity,
        policy_b_config=policy_b_config,
        db_path=db_path,
    )
    summary = replay["summary"]
    cfg = replay["policy_b_config"]
    policy_b_version = summary["policy_b"]["policy_version"]
    comparison_counts = {
        "batch_size": summary["batch_size"],
        "policy_a_held": summary["policy_a"]["held_count"],
        "policy_b_held": summary["policy_b"]["held_count"],
        "allowed_to_held": summary["decision_changes"]["allowed_to_held"],
        "held_to_allowed": summary["decision_changes"]["held_to_allowed"],
        "scripted_high_risk_newly_held": summary["scripted_high_risk"]["newly_held_by_policy_b"],
        "scripted_high_risk_newly_released": summary["scripted_high_risk"]["newly_released_by_policy_b"],
        "scripted_high_risk_still_allowed": summary["scripted_high_risk"]["still_allowed_both"],
        "legitimate_newly_held": summary["legitimate_newly_held"]["total"],
        "legitimate_newly_allowed": summary["legitimate_newly_allowed"],
        "policy_b_capacity_status": summary["workload"]["policy_b"]["status_label"],
        "policy_b_config": cfg,
    }

    actor = SIMULATED_ACTORS[reviewer_id]
    decision_id = _new_id("POL")
    now = _now_iso()

    with _DB_LOCK:
        conn = _connect_policy_db(db_path)
        try:
            conn.begin()
            conn.execute(
                """
                INSERT INTO policy_decisions (
                    decision_id, session_id, dataset_version, policy_a_version, policy_b_version,
                    outcome, outcome_label, rationale, reviewer_id, reviewer_name, review_capacity,
                    summary_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    decision_id,
                    session_id,
                    DATASET_VERSION,
                    POLICY_A_VERSION,
                    policy_b_version,
                    normalized_outcome,
                    VALID_DECISION_OUTCOMES[normalized_outcome],
                    cleaned_rationale,
                    reviewer_id,
                    actor["label"],
                    int(review_capacity),
                    json.dumps(comparison_counts),
                    now,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    return get_policy_lab_state(session_id, db_path=db_path)


def activate_sandbox_policy(
    session_id: str,
    decision_id: str,
    actor_id: str = "approver_david",
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Explicitly activate Policy B (and its saved tuned config) in sandbox after 'approve_sandbox'."""
    if actor_id not in SIMULATED_ACTORS:
        raise ValueError(f"Unknown simulated actor '{actor_id}'.")

    actor = SIMULATED_ACTORS[actor_id]
    now = _now_iso()

    with _DB_LOCK:
        conn = _connect_policy_db(db_path)
        try:
            conn.begin()
            dec = conn.fetchone(
                "SELECT * FROM policy_decisions WHERE decision_id = ? AND session_id = ?",
                (decision_id, session_id),
            )
            if dec is None:
                raise KeyError(f"Policy decision '{decision_id}' not found in current session.")
            if dec["outcome"] != "approve_sandbox":
                raise ConflictError(
                    "Only a saved 'Approve for sandbox use' decision can activate Policy B in the sandbox."
                )

            parsed_summary = json.loads(dec["summary_json"])
            dec_cfg = normalize_policy_b_config(parsed_summary.get("policy_b_config"))
            target = policy_b_descriptor(dec_cfg)

            current = _load_active_sandbox_row(conn, session_id)
            prev_id = current["active_policy_id"]
            prev_ver = current["active_policy_version"]
            if prev_id == POLICY_B_ID:
                prev_id = POLICY_A_ID
                prev_ver = POLICY_A_VERSION

            conn.execute(
                """
                INSERT INTO sandbox_policy_state (
                    session_id, active_policy_id, active_policy_version, activated_by_decision_id,
                    previous_policy_id, previous_policy_version, updated_at, updated_by, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    active_policy_id = excluded.active_policy_id,
                    active_policy_version = excluded.active_policy_version,
                    activated_by_decision_id = excluded.activated_by_decision_id,
                    previous_policy_id = excluded.previous_policy_id,
                    previous_policy_version = excluded.previous_policy_version,
                    updated_at = excluded.updated_at,
                    updated_by = excluded.updated_by,
                    note = excluded.note
                """,
                (
                    session_id,
                    target["policy_id"],
                    target["policy_version"],
                    decision_id,
                    prev_id,
                    prev_ver,
                    now,
                    actor["label"],
                    (
                        f"Policy B ({target['policy_version']}) activated in sandbox via decision "
                        f"{decision_id}. Prior policy ({prev_ver}) preserved for instant restore."
                    ),
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    return get_policy_lab_state(session_id, db_path=db_path)


def revert_sandbox_policy(
    session_id: str,
    actor_id: str = "approver_david",
    reason: str = "Restored baseline Policy A in sandbox",
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Restore Policy A — Baseline in sandbox while preserving decision audit trail."""
    if actor_id not in SIMULATED_ACTORS:
        raise ValueError(f"Unknown simulated actor '{actor_id}'.")

    actor = SIMULATED_ACTORS[actor_id]
    now = _now_iso()
    baseline = POLICY_CATALOG[POLICY_A_ID]

    with _DB_LOCK:
        conn = _connect_policy_db(db_path)
        try:
            conn.begin()
            current = _load_active_sandbox_row(conn, session_id)
            prev_id = current["active_policy_id"]
            prev_ver = current["active_policy_version"]

            conn.execute(
                """
                INSERT INTO sandbox_policy_state (
                    session_id, active_policy_id, active_policy_version, activated_by_decision_id,
                    previous_policy_id, previous_policy_version, updated_at, updated_by, note
                ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    active_policy_id = excluded.active_policy_id,
                    active_policy_version = excluded.active_policy_version,
                    activated_by_decision_id = NULL,
                    previous_policy_id = excluded.previous_policy_id,
                    previous_policy_version = excluded.previous_policy_version,
                    updated_at = excluded.updated_at,
                    updated_by = excluded.updated_by,
                    note = excluded.note
                """,
                (
                    session_id,
                    baseline["policy_id"],
                    baseline["policy_version"],
                    prev_id,
                    prev_ver,
                    now,
                    actor["label"],
                    (
                        f"Restored {baseline['policy_name']} ({baseline['policy_version']}) "
                        f"in sandbox: {(reason or '').strip()}"
                    ),
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    return get_policy_lab_state(session_id, db_path=db_path)


def evaluate_with_active_sandbox_policy(
    session_id: str,
    payment_input: dict | None = None,
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Evaluate a simulated supplier payment using whichever policy is currently active in sandbox."""
    if payment_input is None:
        sample = {
            "payment_id": "SIM-TEST-BNK01",
            "supplier_id": "SUP-TEST-01",
            "supplier_name": "Kestrel Industrial Supply Co",
            "amount_usd": 42_500.0,
            "currency": "USD",
            "destination_country": "GB",
            "prior_destination_account": "SYN-GB-1042-8811",
            "destination_account": "SYN-GB-2910-4402",
            "bank_details_changed": True,
            "bank_change_verification_status": "not_verified",
            "verification_checked_at": None,
            "verification_detail": (
                "Destination account changed on invoice submission; independent callback has not been completed."
            ),
            "intermediary_count": 1,
            "screening_status": "no_match",
            "stated_reason": "Monthly component invoice to updated bank account",
            "submitted_at": _now_iso(),
        }
    else:
        sample = {
            "payment_id": str(payment_input.get("payment_id") or "SIM-TEST-CUSTOM"),
            "supplier_id": str(payment_input.get("supplier_id") or "SUP-CUSTOM"),
            "supplier_name": str(payment_input.get("supplier_name") or "Custom Sandbox Supplier"),
            "amount_usd": float(payment_input.get("amount_usd", 42_500.0)),
            "currency": str(payment_input.get("currency") or "USD").upper(),
            "destination_country": str(payment_input.get("destination_country") or "US").upper(),
            "prior_destination_account": str(
                payment_input.get("prior_destination_account") or "SYN-US-1001-2201"
            ),
            "destination_account": str(
                payment_input.get("destination_account") or "SYN-US-2991-8802"
            ),
            "bank_details_changed": bool(payment_input.get("bank_details_changed", True)),
            "bank_change_verification_status": str(
                payment_input.get("bank_change_verification_status") or "not_verified"
            ),
            "verification_checked_at": payment_input.get("verification_checked_at"),
            "verification_detail": str(
                payment_input.get("verification_detail")
                or "Sandbox evaluation sample verification state."
            ),
            "intermediary_count": int(payment_input.get("intermediary_count", 0)),
            "screening_status": str(payment_input.get("screening_status") or "no_match"),
            "stated_reason": str(
                payment_input.get("stated_reason") or "Sandbox sample payment evaluation"
            ),
            "submitted_at": _now_iso(),
        }

    state = get_policy_lab_state(session_id, db_path=db_path)
    active_policy = state["active_sandbox_policy"]
    evaluation = evaluate_payment(
        sample,
        active_policy["active_policy_id"],
        policy_b_config=active_policy.get("active_policy_b_config"),
    )
    return {
        "synthetic_notice": SYNTHETIC_NOTICE,
        "active_sandbox_policy": active_policy,
        "payment_input": sample,
        "evaluation": evaluation,
    }


def reset_policy_lab_session(
    session_id: str,
    db_path: Path = POLICY_LAB_DB_PATH,
) -> dict:
    """Reset persisted Policy Lab decisions and active sandbox policy strictly for session_id."""
    with _DB_LOCK:
        conn = _connect_policy_db(db_path)
        try:
            conn.begin()
            cur_d = conn.execute(
                "DELETE FROM policy_decisions WHERE session_id = ?",
                (session_id,),
            )
            cur_s = conn.execute(
                "DELETE FROM sandbox_policy_state WHERE session_id = ?",
                (session_id,),
            )
            conn.commit()
            return {
                "session_id": session_id,
                "deleted_decisions": cur_d.rowcount,
                "deleted_sandbox_states": cur_s.rowcount,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
