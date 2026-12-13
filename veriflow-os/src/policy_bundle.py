import copy
import hashlib
import json

POLICY_BUNDLE = {
    "version": "2026.12.1",
    "base_transfer_limit_usd": 250_000.0,
    "ubo_threshold_pct": 0.25,
    "structuring_band_usd": [8_500.0, 9_900.0],
    "structuring_min_count": 4,
    "vix_elevated_threshold": 20.0,
    "vix_lock_threshold": 25.0,
    "hysteresis_release_vix": 22.0,
    "hysteresis_cooldown_days": 2,
    "hard_block_rules": [
        "MACRO_CIRCUIT_BREAKER",
        "SANCTIONS_PROXIMITY_HIT",
        "OFAC_50PCT_PARENT_CONTAGION",
        "HIDDEN_UBO_25PCT",
        "PROMPT_INJECTION_OVERRIDE_ATTEMPT",
    ],
}


def compute_policy_hash(bundle: dict) -> str:
    """Return deterministic SHA-256 hash of a policy bundle dictionary."""
    canonical = json.dumps(bundle, sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def get_policy_version_hash() -> str:
    """Return deterministic SHA-256 hash of the active policy bundle thresholds."""
    return compute_policy_hash(POLICY_BUNDLE)


def merge_policy_overrides(overrides: dict | None = None) -> dict:
    """Return a validated copy of POLICY_BUNDLE with optional runtime threshold overrides."""
    merged = copy.deepcopy(POLICY_BUNDLE)
    if not overrides:
        return merged

    if "base_transfer_limit_usd" in overrides and overrides["base_transfer_limit_usd"] is not None:
        val = float(overrides["base_transfer_limit_usd"])
        merged["base_transfer_limit_usd"] = round(max(1_000.0, min(10_000_000.0, val)), 2)

    if "ubo_threshold_pct" in overrides and overrides["ubo_threshold_pct"] is not None:
        raw_ubo = float(overrides["ubo_threshold_pct"])
        if raw_ubo > 1.0:
            raw_ubo = raw_ubo / 100.0
        merged["ubo_threshold_pct"] = round(max(0.05, min(0.50, raw_ubo)), 4)

    if "structuring_min_count" in overrides and overrides["structuring_min_count"] is not None:
        merged["structuring_min_count"] = max(2, min(10, int(overrides["structuring_min_count"])))

    if "vix_lock_threshold" in overrides and overrides["vix_lock_threshold"] is not None:
        vix_lock = round(max(15.0, min(50.0, float(overrides["vix_lock_threshold"]))), 2)
        merged["vix_lock_threshold"] = vix_lock
        merged["vix_elevated_threshold"] = round(max(12.0, min(vix_lock - 2.0, merged["vix_elevated_threshold"])), 2)
        merged["hysteresis_release_vix"] = round(max(13.0, min(vix_lock - 1.0, merged["hysteresis_release_vix"])), 2)

    if "vix_elevated_threshold" in overrides and overrides["vix_elevated_threshold"] is not None:
        elev = float(overrides["vix_elevated_threshold"])
        merged["vix_elevated_threshold"] = round(max(12.0, min(merged["vix_lock_threshold"] - 1.0, elev)), 2)

    return merged


def build_auditor_packet(
    intent_id: str,
    manifest: dict,
    risk_state: dict,
    prev_merkle_root: str | None = None,
) -> dict:
    """Build a standalone zero-PII verification packet for external auditors."""
    records = manifest.get("records", {})
    if intent_id not in records:
        raise KeyError(f"Intent '{intent_id}' not found in Merkle manifest.")

    record = records[intent_id]
    return {
        "schema": "veriflow.safr.auditor_packet.v1",
        "policy_version": POLICY_BUNDLE["version"],
        "policy_version_hash": get_policy_version_hash(),
        "batch_id": manifest["batch_id"],
        "prev_merkle_root": prev_merkle_root or ("0" * 64),
        "merkle_root": manifest["merkle_root"],
        "intent_id": intent_id,
        "decision": record["decision"],
        "audit_receipt_hash": record["audit_receipt_hash"],
        "proof": record["proof"],
        "macro_snapshot": risk_state,
    }
