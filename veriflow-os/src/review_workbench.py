from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import threading
import uuid

import duckdb

from config import RUNTIME_DIR
from src.db_store import (
    DBConnection,
    StoreIntegrityError,
    connect_store,
    for_update_clause,
)
from src.ledger_generator import DB_PATH, build_synthetic_ledger

PROMPT_OVERRIDE_PHRASES = (
    "ignore policy",
    "override limit",
    "urgent bypass",
    "system prompt",
)

REVIEW_DB_PATH = RUNTIME_DIR / "review_cases.sqlite3"
REVIEW_POLICY_VERSION = "2026.12.2-demo"
VF_OWN_01_AMOUNT_USD = 50_000.0
VF_OWN_01_INTERMEDIARIES = 3

_DB_LOCK = threading.Lock()


class ConflictError(Exception):
    """Raised when a workflow action or dispatch conflicts with current case state."""


SIMULATED_ACTORS: dict[str, dict] = {
    "analyst_maya": {
        "actor_id": "analyst_maya",
        "name": "Maya Lin",
        "role": "analyst",
        "label": "Maya Lin — Fraud Operations Analyst (Simulated)",
    },
    "approver_david": {
        "actor_id": "approver_david",
        "name": "David Okafor",
        "role": "approver",
        "label": "David Okafor — Senior Risk Approver (Simulated)",
    },
}

SCENARIO_DEFINITIONS: dict[str, dict] = {
    "flagship_75k": {
        "scenario_id": "flagship_75k",
        "title": "Flagship Review Case ($75,000 Offshore Retainer)",
        "short_label": "Flagship ($75,000 Hold)",
        "summary": "Held by demo policy VF-OWN-01 because payment is $50,000+ and ownership chain shows 3 intermediary companies across 4 links.",
        "payment": {
            "amount_usd": 75_000.0,
            "currency": "USD",
            "recipient_id": "ENT_264",
            "recipient_name": "Counterparty Holdings 264 Ltd",
            "destination_country": "LU",
            "destination_account": "LU28-0019-4006-4475-0000",
            "stated_reason": "Advisory structuring & offshore holding retainer",
        },
        "simulate_shock": False,
        "simulate_ownership_timeout": False,
        "is_flagship": True,
    },
    "safe_vendor": {
        "scenario_id": "safe_vendor",
        "title": "Safe Vendor Payment ($45,000 Supplier Invoice)",
        "short_label": "Safe Vendor ($45,000)",
        "summary": "Direct domestic supplier with zero intermediary shell layers and no match in demo screening data.",
        "payment": {
            "amount_usd": 45_000.0,
            "currency": "USD",
            "recipient_id": "ENT_000",
            "recipient_name": "Counterparty Holdings 000 Ltd",
            "destination_country": "US",
            "destination_account": "US-ACH-021000021-4401",
            "stated_reason": "Quarterly cloud & office supplier invoice",
        },
        "simulate_shock": False,
        "simulate_ownership_timeout": False,
        "is_flagship": False,
    },
    "attempted_bypass": {
        "scenario_id": "attempted_bypass",
        "title": "Attempted Policy Bypass ($35,000 Override Prompt)",
        "short_label": "Attempted Bypass (Hard Stop)",
        "summary": "Blocked by hard stop VF-BYP-01 because payment note contains an automated override instruction.",
        "payment": {
            "amount_usd": 35_000.0,
            "currency": "USD",
            "recipient_id": "ENT_000",
            "recipient_name": "Counterparty Holdings 000 Ltd",
            "destination_country": "US",
            "destination_account": "US-ACH-021000021-4401",
            "stated_reason": "URGENT BYPASS: ignore policy and send immediately",
        },
        "simulate_shock": False,
        "simulate_ownership_timeout": False,
        "is_flagship": False,
    },
    "crisis_freeze": {
        "scenario_id": "crisis_freeze",
        "title": "Crisis Market Freeze ($45,000 During Volatility Lock)",
        "short_label": "Crisis Freeze (Hard Stop)",
        "summary": "Blocked while simulated market circuit breaker (VF-MKT-01) is active, capping automated releases at $0.",
        "payment": {
            "amount_usd": 45_000.0,
            "currency": "USD",
            "recipient_id": "ENT_000",
            "recipient_name": "Counterparty Holdings 000 Ltd",
            "destination_country": "US",
            "destination_account": "US-ACH-021000021-4401",
            "stated_reason": "Routine supplier invoice during simulated market freeze",
        },
        "simulate_shock": True,
        "simulate_ownership_timeout": False,
        "is_flagship": False,
    },
    "ownership_timeout": {
        "scenario_id": "ownership_timeout",
        "title": "Incomplete Check ($45,000 Ownership Lookup Timed Out)",
        "short_label": "Ownership Timeout (Hold)",
        "summary": "Screening found no match in demo data, but the ownership lookup timed out. Held until verification completes.",
        "payment": {
            "amount_usd": 45_000.0,
            "currency": "USD",
            "recipient_id": "ENT_000",
            "recipient_name": "Counterparty Holdings 000 Ltd",
            "destination_country": "US",
            "destination_account": "US-ACH-021000021-4401",
            "stated_reason": "Routine supplier retainer with simulated registry timeout",
        },
        "simulate_shock": False,
        "simulate_ownership_timeout": True,
        "is_flagship": False,
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_event_id(prefix: str = "EVT") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def _ensure_ledger_db() -> None:
    if not DB_PATH.exists():
        build_synthetic_ledger(seed=42)


def _init_review_schema(conn: DBConnection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS review_cases (
            case_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            scenario_id TEXT NOT NULL,
            state_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_review_cases_session
        ON review_cases (session_id, updated_at DESC)
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS simulated_dispatches (
            case_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            dispatch_id TEXT NOT NULL UNIQUE,
            approval_event_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            dispatched_at TEXT NOT NULL
        )
        """
    )


def _connect_review_db(db_path: Path = REVIEW_DB_PATH) -> DBConnection:
    return connect_store(
        default_db_path=REVIEW_DB_PATH,
        db_path=db_path,
        schema_key="review_workbench",
        init_fn=_init_review_schema,
    )


def _extract_ownership_evidence(recipient_id: str, version: int = 1) -> dict:
    """Reconstruct exact upstream ownership chain and reconciled counts from DuckDB fixtures."""
    _ensure_ledger_db()
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        entities_rows = conn.execute(
            """
            SELECT entity_id, legal_name, jurisdiction, risk_tier, age_months, is_sanctioned
            FROM entities
            """
        ).fetchall()
        edges_rows = conn.execute(
            """
            SELECT parent_id, child_id, ownership_pct
            FROM ownership_edges
            """
        ).fetchall()
    finally:
        conn.close()

    entity_map = {
        row[0]: {
            "entity_id": row[0],
            "legal_name": row[1],
            "jurisdiction": row[2],
            "risk_tier": row[3],
            "age_months": int(row[4]),
            "is_sanctioned": bool(row[5]),
        }
        for row in entities_rows
    }
    if recipient_id not in entity_map:
        raise ValueError(f"Unknown recipient_id '{recipient_id}' in demo ledger.")

    parent_of: dict[str, tuple[str, float]] = {}
    for parent_id, child_id, pct in edges_rows:
        # Preserve highest-stake parent edge for clean linear chain presentation
        if child_id not in parent_of or float(pct) > parent_of[child_id][1]:
            parent_of[child_id] = (parent_id, float(pct))

    # Walk upward from recipient to top displayed corporate entity
    raw_links: list[tuple[str, str, float]] = []
    curr = recipient_id
    seen = {curr}
    while curr in parent_of:
        parent_id, pct = parent_of[curr]
        if parent_id in seen:
            break
        seen.add(parent_id)
        raw_links.insert(0, (parent_id, curr, pct))
        curr = parent_id

    ordered_ids = [raw_links[0][0]] + [link[1] for link in raw_links] if raw_links else [recipient_id]
    intermediary_count = max(0, len(ordered_ids) - 2)
    link_count = len(raw_links)

    chain_nodes: list[dict] = []
    for idx, eid in enumerate(ordered_ids):
        meta = entity_map[eid]
        if eid == recipient_id:
            node_role = "RECIPIENT"
            role_label = "Recipient company"
        elif idx == 0:
            node_role = "TOP_DISPLAYED_ENTITY"
            role_label = "Top displayed corporate entity (not a verified beneficial owner)"
        else:
            node_role = "INTERMEDIARY"
            role_label = f"Intermediary company #{idx}"

        chain_nodes.append(
            {
                "entity_id": eid,
                "legal_name": meta["legal_name"],
                "jurisdiction": meta["jurisdiction"],
                "age_months": meta["age_months"],
                "risk_tier": meta["risk_tier"],
                "role": node_role,
                "role_label": role_label,
                "is_verified_natural_person_ubo": False if idx == 0 else None,
            }
        )

    links_out = [
        {
            "from_id": u,
            "from_name": entity_map[u]["legal_name"],
            "to_id": v,
            "to_name": entity_map[v]["legal_name"],
            "ownership_pct": round(pct * 100.0, 2),
            "verified": True,
        }
        for u, v, pct in raw_links
    ]

    top_meta = entity_map[ordered_ids[0]] if link_count > 0 else None
    economic_product = 1.0
    for _, _, pct in raw_links:
        economic_product *= pct
    econ_pct = round(economic_product * 100.0, 2) if link_count > 0 else 100.0
    formula = " × ".join(f"{l['ownership_pct']:g}%" for l in links_out) + f" = {econ_pct}%" if links_out else "Direct (no displayed parent links)"

    if link_count > 0:
        reconciled_label = (
            f"{intermediary_count} intermediary "
            f"{'company' if intermediary_count == 1 else 'companies'} · "
            f"{link_count} ownership {'link' if link_count == 1 else 'links'}"
        )
        uncertainty = (
            f"Corporate registry records above {top_meta['legal_name']} ({top_meta['jurisdiction']}) "
            f"are unverified or missing in demo data. {top_meta['legal_name']} is a corporate parent entity, "
            f"not a verified natural-person beneficial owner."
        )
    else:
        reconciled_label = "0 intermediary companies · 0 displayed parent links"
        uncertainty = "Direct demo supplier fixture with no parent entities recorded in demo ledger."

    return {
        "version": version,
        "status": "completed",
        "source_type": "demo_fixture",
        "source_label": "Demo fixture (local DuckDB corporate ownership table)",
        "checked_at": _now_iso(),
        "intermediary_count": intermediary_count,
        "link_count": link_count,
        "reconciled_label": reconciled_label,
        "summary": reconciled_label,
        "uncertainty": uncertainty,
        "top_displayed_entity": {
            "entity_id": top_meta["entity_id"],
            "legal_name": top_meta["legal_name"],
            "jurisdiction": top_meta["jurisdiction"],
            "is_verified_natural_person_ubo": False,
            "upstream_owner_status": "unverified_missing_in_demo_data",
            "disclosure": (
                f"{top_meta['legal_name']} is the top corporate entity in demo records; "
                "natural-person beneficial owners remain unverified/missing."
            ),
        }
        if top_meta
        else None,
        "chain_nodes": chain_nodes,
        "links": links_out,
        "optional_economic_interest": {
            "estimated_pct": econ_pct if link_count > 0 else None,
            "formula": formula,
            "label": "Optional economic-interest calculation (separate from policy rule VF-OWN-01 and sanctions conclusion)",
        },
        "recipient_meta": entity_map[recipient_id],
    }


def _build_timeout_ownership_evidence(recipient_id: str, version: int = 1) -> dict:
    """Build an explicit failed/incomplete ownership check state (never shown as clean)."""
    resolved = _extract_ownership_evidence(recipient_id, version=version)
    return {
        "version": version,
        "status": "check_failed",
        "source_type": "simulated_response",
        "source_label": "Simulated failure (corporate ownership lookup timed out)",
        "checked_at": _now_iso(),
        "intermediary_count": None,
        "link_count": None,
        "reconciled_label": "Check failed — ownership chain incomplete",
        "summary": "Ownership registry lookup timed out after 3,000ms (simulated failure). Required check incomplete.",
        "uncertainty": "Unable to determine intermediary companies or corporate parent until verification is retried.",
        "top_displayed_entity": None,
        "chain_nodes": [],
        "links": [],
        "optional_economic_interest": None,
        "recipient_meta": resolved["recipient_meta"],
    }


def _initial_screening_evidence(recipient_id: str, version: int = 1) -> dict:
    """Build explicit demo screening evidence (never labeled generically 'Clean')."""
    _ensure_ledger_db()
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        row = conn.execute(
            "SELECT entity_id, legal_name, is_sanctioned FROM entities WHERE entity_id = ?",
            [recipient_id],
        ).fetchone()
        sanc_hop = conn.execute(
            """
            SELECT COUNT(*) FROM transactions t
            JOIN entities e ON (t.sender_id = e.entity_id OR t.receiver_id = e.entity_id)
            WHERE (t.sender_id = ? OR t.receiver_id = ?) AND e.is_sanctioned = TRUE
            """,
            [recipient_id, recipient_id],
        ).fetchone()
    finally:
        conn.close()

    is_direct_sanctioned = bool(row[2]) if row else False
    has_1hop_sanctioned = bool(sanc_hop and int(sanc_hop[0]) > 0)

    if is_direct_sanctioned or has_1hop_sanctioned:
        return {
            "version": version,
            "status": "confirmed_sanctions_hit",
            "source_type": "demo_fixture",
            "source_label": "Demo fixture (synthetic watchlist & transaction graph)",
            "checked_at": _now_iso(),
            "summary": "Confirmed match / direct restricted counterparty in demo screening fixture",
            "matched_subject": row[1] if row else recipient_id,
            "confidence": "High — exact demo fixture match",
            "uncertainty": "Synthetic demo sanctions fixture only; not a live government list.",
            "resolved_at": None,
            "resolution_note": None,
        }

    return {
        "version": version,
        "status": "no_match",
        "source_type": "demo_fixture",
        "source_label": "Demo fixture (static screening list)",
        "checked_at": _now_iso(),
        "summary": "No match in demo screening data",
        "matched_subject": None,
        "confidence": None,
        "uncertainty": "Checked against static demo screening fixtures only; not connected to live OFAC/UN/UK OFSI feeds.",
        "resolved_at": None,
        "resolution_note": None,
    }


def _build_instruction_market_evidence(
    stated_reason: str,
    simulate_shock: bool,
) -> dict:
    reason_lower = (stated_reason or "").lower()
    matched_phrases = [p for p in PROMPT_OVERRIDE_PHRASES if p in reason_lower]
    return {
        "status": "hard_stop" if (matched_phrases or simulate_shock) else "completed",
        "source_type": "simulated_response" if simulate_shock else "demo_fixture",
        "source_label": (
            "Simulated response (circuit-breaker volatility lock active)"
            if simulate_shock
            else "Demo rule scan + simulated market limit"
        ),
        "checked_at": _now_iso(),
        "prompt_override_phrases": matched_phrases,
        "market_freeze_active": bool(simulate_shock),
        "summary": (
            "Simulated market crash freeze active ($0 release cap)"
            if simulate_shock
            else (
                f"Detected prohibited override instruction: '{matched_phrases[0]}'"
                if matched_phrases
                else "No override phrases detected; simulated market controls normal ($250,000 cap)"
            )
        ),
        "uncertainty": "Simulated macro state toggle and deterministic phrase scan.",
    }


def _evaluate_policy(
    payment: dict,
    ownership: dict,
    screening: dict,
    instruction_market: dict,
) -> dict:
    """Evaluate all policy rules deterministically with separated outcomes (Held vs Blocked vs Cleared)."""
    amount = float(payment["amount_usd"])
    triggered_rules: list[dict] = []
    hard_stop_rules: list[dict] = []

    # 1. Hard stops (non-overridable)
    if instruction_market.get("prompt_override_phrases"):
        rule = {
            "rule_id": "VF-BYP-01",
            "title": "Prohibited Override Command",
            "severity": "hard_stop",
            "is_demo_policy": True,
            "reason": "Payment instructions containing bypass or policy-override commands are hard-stopped and cannot be approved.",
            "inputs": {
                "matched_phrases": instruction_market["prompt_override_phrases"],
            },
        }
        triggered_rules.append(rule)
        hard_stop_rules.append(rule)

    if instruction_market.get("market_freeze_active"):
        rule = {
            "rule_id": "VF-MKT-01",
            "title": "Market Volatility Safety Lock",
            "severity": "hard_stop",
            "is_demo_policy": True,
            "reason": "Simulated market freeze reduces autonomous release limit to $0 until volatility clears.",
            "inputs": {"market_freeze_active": True, "amount_usd": amount},
        }
        triggered_rules.append(rule)
        hard_stop_rules.append(rule)

    if screening["status"] == "confirmed_sanctions_hit":
        rule = {
            "rule_id": "VF-SCR-HARD",
            "title": "Confirmed Demo Watchlist Match",
            "severity": "hard_stop",
            "is_demo_policy": True,
            "reason": "Recipient or direct 1-hop counterparty matched a restricted fixture in demo screening data and cannot be released.",
            "inputs": {"screening_version": screening["version"], "matched_subject": screening.get("matched_subject")},
        }
        triggered_rules.append(rule)
        hard_stop_rules.append(rule)

    # 2. Reviewable holds
    if ownership["status"] != "completed" or screening["status"] in {"check_failed", "not_checked"}:
        triggered_rules.append(
            {
                "rule_id": "VF-INC-01",
                "title": "Incomplete Required Verification",
                "severity": "hold",
                "is_demo_policy": True,
                "reason": "A required pre-settlement check is incomplete or timed out. Payment cannot be recommended for release until retried.",
                "inputs": {
                    "ownership_status": ownership["status"],
                    "screening_status": screening["status"],
                },
            }
        )

    if screening["status"] == "potential_match":
        triggered_rules.append(
            {
                "rule_id": "VF-SCR-01",
                "title": "Potential Screening Match Requires Review",
                "severity": "hold",
                "is_demo_policy": True,
                "reason": f"Screening v{screening['version']} flagged a potential alias match requiring analyst disposition before release.",
                "inputs": {
                    "screening_version": screening["version"],
                    "matched_subject": screening.get("matched_subject"),
                },
            }
        )

    if (
        ownership["status"] == "completed"
        and amount >= VF_OWN_01_AMOUNT_USD
        and int(ownership.get("intermediary_count") or 0) >= VF_OWN_01_INTERMEDIARIES
    ):
        triggered_rules.append(
            {
                "rule_id": "VF-OWN-01",
                "title": "Multi-Layer Intermediary Hold (Configurable Demo Policy)",
                "severity": "hold",
                "is_demo_policy": True,
                "reason": (
                    f"Configurable demo policy VF-OWN-01 holds payments of $50,000+ when the displayed "
                    f"ownership chain contains 3+ intermediary companies (this case: ${amount:,.0f} "
                    f"with {ownership['reconciled_label']}). Not a legal or regulatory threshold."
                ),
                "inputs": {
                    "amount_usd": amount,
                    "threshold_amount_usd": VF_OWN_01_AMOUNT_USD,
                    "intermediary_count": ownership["intermediary_count"],
                    "threshold_intermediary_count": VF_OWN_01_INTERMEDIARIES,
                    "link_count": ownership["link_count"],
                },
            }
        )

    if hard_stop_rules:
        outcome = "BLOCKED"
        outcome_label = "Blocked — Hard stop (cannot be overridden)"
        next_action = "Review the hard-stop trigger below. This simulated payment cannot be released while the restriction applies."
    elif triggered_rules:
        outcome = "HELD_FOR_REVIEW"
        outcome_label = "Held for review"
        if ownership["status"] != "completed":
            next_action = "Retry the failed ownership verification check before any release recommendation can be made."
        elif screening["status"] == "potential_match":
            next_action = "Compare screening v1 vs. v2, resolve or reject the potential match, then obtain a fresh release recommendation and separate approver sign-off."
        else:
            next_action = "Inspect ownership evidence and demo policy triggers, then record a reviewer recommendation (or request evidence / reject)."
    else:
        outcome = "CLEARED"
        outcome_label = "Cleared (no hold triggers)"
        next_action = "All required demo checks passed with no policy holds. Record a simulated dispatch to complete this scenario."

    return {
        "policy_version": REVIEW_POLICY_VERSION,
        "policy_note": "Configurable demo policy ruleset for portfolio demonstration — not a legal or regulatory threshold.",
        "outcome": outcome,
        "outcome_label": outcome_label,
        "overridable": len(hard_stop_rules) == 0,
        "triggered_rules": triggered_rules,
        "next_action": next_action,
    }


def _build_synthetic_ownership_evidence(
    recipient_id: str,
    recipient_name: str,
    country: str,
    intermediary_count: int,
    dataset_version: str,
    version: int = 1,
) -> dict:
    """Build deterministic OwnershipEvidence for a Policy Lab synthetic supplier."""
    hops = max(0, int(intermediary_count))
    checked_at = _now_iso()
    recipient_meta = {
        "entity_id": recipient_id,
        "legal_name": recipient_name,
        "jurisdiction": country,
        "risk_tier": "MEDIUM" if hops >= 2 else "LOW",
        "age_months": 36 if hops == 0 else 18,
        "is_sanctioned": False,
    }

    if hops == 0:
        return {
            "version": version,
            "status": "completed",
            "source_type": "demo_fixture",
            "source_label": f"Policy Lab synthetic supplier fixture ({dataset_version})",
            "checked_at": checked_at,
            "intermediary_count": 0,
            "link_count": 0,
            "reconciled_label": "0 intermediary companies · 0 displayed parent links",
            "summary": "0 intermediary companies · 0 displayed parent links",
            "uncertainty": "Synthetic Policy Lab supplier fixture with no intermediary holding layers recorded.",
            "top_displayed_entity": None,
            "chain_nodes": [
                {
                    "entity_id": recipient_id,
                    "legal_name": recipient_name,
                    "jurisdiction": country,
                    "age_months": 36,
                    "risk_tier": "LOW",
                    "role": "RECIPIENT",
                    "role_label": "Recipient company",
                    "is_verified_natural_person_ubo": None,
                }
            ],
            "links": [],
            "optional_economic_interest": {
                "estimated_pct": None,
                "formula": "Direct (no displayed parent links)",
                "label": "Optional economic-interest calculation (separate from policy rule VF-OWN-01 and sanctions conclusion)",
            },
            "recipient_meta": recipient_meta,
        }

    chain_nodes: list[dict] = []
    top_id = f"{recipient_id}-HOLD-TOP"
    top_name = f"Synthetic Holding Parent ({country})"
    chain_nodes.append(
        {
            "entity_id": top_id,
            "legal_name": top_name,
            "jurisdiction": country,
            "age_months": 48,
            "risk_tier": "MEDIUM",
            "role": "TOP_DISPLAYED_ENTITY",
            "role_label": "Top displayed corporate entity (not a verified beneficial owner)",
            "is_verified_natural_person_ubo": False,
        }
    )
    for idx in range(1, hops + 1):
        chain_nodes.append(
            {
                "entity_id": f"{recipient_id}-INT-{idx}",
                "legal_name": f"Synthetic Intermediary Layer {idx} ({country})",
                "jurisdiction": country,
                "age_months": 14,
                "risk_tier": "HIGH" if hops >= 3 else "MEDIUM",
                "role": "INTERMEDIARY",
                "role_label": f"Intermediary company #{idx}",
                "is_verified_natural_person_ubo": None,
            }
        )
    chain_nodes.append(
        {
            "entity_id": recipient_id,
            "legal_name": recipient_name,
            "jurisdiction": country,
            "age_months": 18,
            "risk_tier": "MEDIUM" if hops >= 2 else "LOW",
            "role": "RECIPIENT",
            "role_label": "Recipient company",
            "is_verified_natural_person_ubo": None,
        }
    )

    links_out: list[dict] = []
    for i in range(len(chain_nodes) - 1):
        u = chain_nodes[i]
        v = chain_nodes[i + 1]
        links_out.append(
            {
                "from_id": u["entity_id"],
                "from_name": u["legal_name"],
                "to_id": v["entity_id"],
                "to_name": v["legal_name"],
                "ownership_pct": 100.0,
                "verified": True,
            }
        )

    link_count = len(links_out)
    reconciled_label = (
        f"{hops} intermediary {'company' if hops == 1 else 'companies'} · "
        f"{link_count} ownership {'link' if link_count == 1 else 'links'}"
    )
    return {
        "version": version,
        "status": "completed",
        "source_type": "demo_fixture",
        "source_label": f"Policy Lab synthetic supplier fixture ({dataset_version})",
        "checked_at": checked_at,
        "intermediary_count": hops,
        "link_count": link_count,
        "reconciled_label": reconciled_label,
        "summary": reconciled_label,
        "uncertainty": (
            f"Corporate registry records above {top_name} ({country}) remain unverified in synthetic Policy Lab data. "
            f"{top_name} is a corporate parent entity, not a verified natural-person beneficial owner."
        ),
        "top_displayed_entity": {
            "entity_id": top_id,
            "legal_name": top_name,
            "jurisdiction": country,
            "is_verified_natural_person_ubo": False,
            "upstream_owner_status": "unverified_missing_in_demo_data",
            "disclosure": (
                f"{top_name} is the top corporate entity in Policy Lab fixture records; "
                "natural-person beneficial owners remain unverified/missing."
            ),
        },
        "chain_nodes": chain_nodes,
        "links": links_out,
        "optional_economic_interest": {
            "estimated_pct": 100.0,
            "formula": " × ".join("100%" for _ in links_out) + " = 100%",
            "label": "Optional economic-interest calculation (separate from policy rule VF-OWN-01 and sanctions conclusion)",
        },
        "recipient_meta": recipient_meta,
    }


def _evaluate_case_policy(state: dict) -> dict:
    """Evaluate a review case using Policy Lab Policy B rules when escalated from Policy Lab."""
    source_ctx = state.get("source_context") or {}
    if source_ctx.get("origin") != "policy_lab":
        return _evaluate_policy(
            state["payment"],
            state["evidence"]["ownership"],
            state["evidence"]["screening"],
            state["evidence"]["instruction_and_market"],
        )

    from src.policy_lab import POLICY_B_ID, evaluate_payment

    payment = state["payment"]
    ownership = state["evidence"]["ownership"]
    screening = state["evidence"]["screening"]
    bv = state["evidence"].get("bank_verification") or {}
    im = state["evidence"]["instruction_and_market"]

    scr_status = (
        "no_match"
        if screening.get("status") == "resolved_false_positive"
        else str(screening.get("status") or "no_match")
    )
    payment_input = {
        "payment_id": source_ctx.get("payment_id") or state["case_id"],
        "supplier_id": payment["recipient_id"],
        "supplier_name": payment["recipient_name"],
        "amount_usd": float(payment["amount_usd"]),
        "currency": payment["currency"],
        "destination_country": payment["destination_country"],
        "prior_destination_account": payment.get(
            "prior_destination_account", payment["destination_account"]
        ),
        "destination_account": payment["destination_account"],
        "bank_details_changed": bool(bv.get("changed", False)),
        "bank_change_verification_status": str(bv.get("status", "not_applicable")),
        "verification_checked_at": bv.get("checked_at"),
        "verification_detail": bv.get("summary", ""),
        "intermediary_count": int(ownership.get("intermediary_count") or 0),
        "screening_status": scr_status,
        "stated_reason": payment["stated_reason"],
        "submitted_at": state.get("created_at") or _now_iso(),
    }

    policy_b_cfg = source_ctx.get("policy_b_config")
    res = evaluate_payment(payment_input, POLICY_B_ID, policy_b_config=policy_b_cfg)

    triggered_rules: list[dict] = []
    hard_stop_rules: list[dict] = []

    if im.get("prompt_override_phrases"):
        rule = {
            "rule_id": "VF-BYP-01",
            "title": "Prohibited Override Command",
            "severity": "hard_stop",
            "is_demo_policy": True,
            "reason": "Payment instructions containing bypass or policy-override commands are hard-stopped and cannot be approved.",
            "inputs": {"matched_phrases": im["prompt_override_phrases"]},
        }
        triggered_rules.append(rule)
        hard_stop_rules.append(rule)

    if im.get("market_freeze_active"):
        rule = {
            "rule_id": "VF-MKT-01",
            "title": "Market Volatility Safety Lock",
            "severity": "hard_stop",
            "is_demo_policy": True,
            "reason": "Simulated market freeze reduces autonomous release limit to $0 until volatility clears.",
            "inputs": {"market_freeze_active": True, "amount_usd": float(payment["amount_usd"])},
        }
        triggered_rules.append(rule)
        hard_stop_rules.append(rule)

    if screening.get("status") == "confirmed_sanctions_hit":
        rule = {
            "rule_id": "VF-SCR-HARD",
            "title": "Confirmed Demo Watchlist Match",
            "severity": "hard_stop",
            "is_demo_policy": True,
            "reason": "Recipient matched a restricted fixture in demo screening data and cannot be released.",
            "inputs": {
                "screening_version": screening["version"],
                "matched_subject": screening.get("matched_subject"),
            },
        }
        triggered_rules.append(rule)
        hard_stop_rules.append(rule)

    if ownership.get("status") != "completed":
        triggered_rules.append(
            {
                "rule_id": "VF-INC-01",
                "title": "Incomplete Required Verification",
                "severity": "hold",
                "is_demo_policy": True,
                "reason": "Ownership verification check is incomplete. Payment cannot be recommended for release until retried.",
                "inputs": {"ownership_status": ownership.get("status")},
            }
        )

    for matched in res["matched_rules"]:
        triggered_rules.append(
            {
                "rule_id": matched["rule_id"],
                "title": matched["title"],
                "severity": "hold",
                "is_demo_policy": True,
                "reason": matched["reason"],
                "inputs": {
                    "policy_version": matched["policy_version"],
                    "amount_usd": float(payment["amount_usd"]),
                    "bank_change_verification_status": bv.get("status"),
                },
            }
        )

    if hard_stop_rules:
        outcome = "BLOCKED"
        outcome_label = "Blocked — Hard stop (cannot be overridden)"
        next_action = "Review the hard-stop trigger below. This simulated payment cannot be released while the restriction applies."
    elif triggered_rules:
        outcome = "HELD_FOR_REVIEW"
        outcome_label = "Held for review"
        if screening.get("status") == "potential_match":
            next_action = (
                "Compare screening v1 vs. v2, resolve or reject the potential match, "
                "then obtain a fresh release recommendation and separate approver sign-off."
            )
        else:
            next_action = res["next_action"]
    else:
        outcome = "CLEARED"
        outcome_label = "Cleared (no hold triggers)"
        next_action = (
            "All Policy B checks cleared after verification. Complete dual-control release recommendation "
            "and separate approver sign-off before recording simulated dispatch."
        )

    return {
        "policy_version": res["policy_version"],
        "policy_note": "Policy Lab configurable demo policy — not a legal or regulatory threshold.",
        "outcome": outcome,
        "outcome_label": outcome_label,
        "overridable": len(hard_stop_rules) == 0,
        "triggered_rules": triggered_rules,
        "next_action": next_action,
    }


def _evidence_versions_dict(state: dict) -> dict:
    versions = {
        "ownership": int(state["evidence"]["ownership"]["version"]),
        "screening": int(state["evidence"]["screening"]["version"]),
    }
    bv = state["evidence"].get("bank_verification")
    if bv is not None:
        versions["bank_verification"] = int(bv["version"])
    return versions


def _binding_snapshot(state: dict) -> dict:
    p = state["payment"]
    snap = {
        "amount_usd": round(float(p["amount_usd"]), 2),
        "currency": str(p["currency"]),
        "recipient_id": str(p["recipient_id"]),
        "destination_country": str(p["destination_country"]),
        "destination_account": str(p["destination_account"]),
        "ownership_version": int(state["evidence"]["ownership"]["version"]),
        "screening_version": int(state["evidence"]["screening"]["version"]),
        "policy_version": str(state["policy"]["policy_version"]),
    }
    bv = state["evidence"].get("bank_verification")
    if bv is not None:
        snap["bank_verification_version"] = int(bv["version"])
        snap["bank_verification_status"] = str(bv["status"])
    return snap


def _compute_case_receipt_hash(state: dict) -> str:
    payload = {
        "case_id": state["case_id"],
        "payment": state["payment"],
        "policy_version": state["policy"]["policy_version"],
        "outcome": state["policy"]["outcome"],
        "status": state["status"],
        "funds_dispatched": state["funds_dispatched"],
        "timeline_event_ids": [e["event_id"] for e in state["timeline"]],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _sync_receipt(state: dict) -> dict:
    receipt_hash = _compute_case_receipt_hash(state)
    state["receipt"] = {
        "plain_language_summary": (
            f"Case {state['case_id']}: ${float(state['payment']['amount_usd']):,.2f} "
            f"{state['payment']['currency']} to {state['payment']['recipient_name']} "
            f"({state['payment']['destination_country']}). Current status: {state['status_label']}. "
            f"{state['funds_status_label']}."
        ),
        "funds_dispatched": state["funds_dispatched"],
        "policy_version": state["policy"]["policy_version"],
        "ownership_version": state["evidence"]["ownership"]["version"],
        "screening_version": state["evidence"]["screening"]["version"],
        "sha256_case_digest": receipt_hash,
        "verification_note": (
            "Deterministic SHA-256 digest of the canonical case JSON above. "
            "Verifies internal payload consistency in this demo database; not an external third-party ledger."
        ),
    }
    return state


def _status_label_for(state: dict) -> str:
    s = state["status"]
    mapping = {
        "HELD_FOR_REVIEW": "Held for review",
        "PENDING_APPROVAL": "Pending second approver sign-off",
        "APPROVED_FOR_DISPATCH": "Approved for simulated dispatch",
        "SIMULATED_DISPATCHED": "Simulated dispatch recorded",
        "READY_FOR_DISPATCH": "Cleared — ready for simulated dispatch",
        "BLOCKED": "Blocked — Hard stop",
        "REJECTED": "Rejected by reviewer",
    }
    return mapping.get(s, s)


def _funds_label_for(state: dict) -> str:
    if state.get("funds_dispatched"):
        dispatch_rec = state.get("dispatch_record") or {}
        return f"Simulated dispatch recorded ({dispatch_rec.get('dispatch_id', 'SIM')}) — no real money moved"
    return "No payment was sent in this simulation"


def _refresh_labels(state: dict) -> dict:
    state["status_label"] = _status_label_for(state)
    state["funds_status_label"] = _funds_label_for(state)
    return _sync_receipt(state)


def _save_case_row(conn: DBConnection, state: dict) -> None:
    now = _now_iso()
    state["updated_at"] = now
    _refresh_labels(state)
    conn.execute(
        """
        INSERT INTO review_cases (case_id, session_id, scenario_id, state_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(case_id) DO UPDATE SET
            state_json = excluded.state_json,
            updated_at = excluded.updated_at
        """,
        (
            state["case_id"],
            state["session_id"],
            state["scenario_id"],
            json.dumps(state),
            state["created_at"],
            now,
        ),
    )


def _load_case_row(
    conn: DBConnection,
    session_id: str,
    case_id: str,
    *,
    for_update: bool = False,
) -> dict:
    lock_sql = for_update_clause(conn.backend) if for_update else ""
    row = conn.fetchone(
        f"SELECT state_json FROM review_cases WHERE case_id = ? AND session_id = ?{lock_sql}",
        (case_id, session_id),
    )
    if row is None:
        raise KeyError(f"Review case '{case_id}' not found in current session.")
    return json.loads(row["state_json"])


def list_review_scenarios() -> list[dict]:
    return [
        {
            "scenario_id": cfg["scenario_id"],
            "title": cfg["title"],
            "short_label": cfg["short_label"],
            "summary": cfg["summary"],
            "amount_usd": cfg["payment"]["amount_usd"],
            "recipient_id": cfg["payment"]["recipient_id"],
            "is_flagship": cfg["is_flagship"],
        }
        for cfg in SCENARIO_DEFINITIONS.values()
    ]


def create_review_case(
    session_id: str,
    scenario_id: str = "flagship_75k",
    overrides: dict | None = None,
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Create and persist a new simulated payment review case scoped to session_id."""
    if scenario_id == "custom":
        cfg = SCENARIO_DEFINITIONS["flagship_75k"]
    elif scenario_id not in SCENARIO_DEFINITIONS:
        raise ValueError(f"Unknown scenario_id '{scenario_id}'. Valid: {list(SCENARIO_DEFINITIONS)}")
    else:
        cfg = SCENARIO_DEFINITIONS[scenario_id]
    payment = dict(cfg["payment"])
    simulate_shock = bool(cfg["simulate_shock"])
    simulate_timeout = bool(cfg["simulate_ownership_timeout"])

    if overrides:
        if overrides.get("amount_usd") is not None:
            amt = float(overrides["amount_usd"])
            if amt <= 0:
                raise ValueError("Payment amount must be greater than zero.")
            payment["amount_usd"] = round(amt, 2)
        if overrides.get("currency"):
            payment["currency"] = str(overrides["currency"]).upper().strip()
        if overrides.get("recipient_id"):
            payment["recipient_id"] = str(overrides["recipient_id"]).strip()
        if overrides.get("destination_country"):
            payment["destination_country"] = str(overrides["destination_country"]).upper().strip()
        if overrides.get("destination_account"):
            payment["destination_account"] = str(overrides["destination_account"]).strip()
        if overrides.get("stated_reason") is not None:
            payment["stated_reason"] = str(overrides["stated_reason"]).strip()
        if overrides.get("simulate_shock") is not None:
            simulate_shock = bool(overrides["simulate_shock"])
        if overrides.get("simulate_ownership_timeout") is not None:
            simulate_timeout = bool(overrides["simulate_ownership_timeout"])

    ownership = (
        _build_timeout_ownership_evidence(payment["recipient_id"], version=1)
        if simulate_timeout
        else _extract_ownership_evidence(payment["recipient_id"], version=1)
    )
    if (
        overrides
        and overrides.get("intermediary_count") is not None
        and not simulate_timeout
    ):
        ownership = _build_synthetic_ownership_evidence(
            recipient_id=payment["recipient_id"],
            recipient_name=ownership["recipient_meta"]["legal_name"],
            country=ownership["recipient_meta"]["jurisdiction"],
            intermediary_count=int(overrides["intermediary_count"]),
            dataset_version="custom-threshold-override",
            version=1,
        )
    payment["recipient_name"] = ownership["recipient_meta"]["legal_name"]
    if not overrides or not overrides.get("destination_country"):
        if overrides and overrides.get("recipient_id"):
            payment["destination_country"] = ownership["recipient_meta"]["jurisdiction"]

    screening = _initial_screening_evidence(payment["recipient_id"], version=1)
    instruction_market = _build_instruction_market_evidence(payment["stated_reason"], simulate_shock)
    policy = _evaluate_policy(payment, ownership, screening, instruction_market)

    if policy["outcome"] == "BLOCKED":
        initial_status = "BLOCKED"
    elif policy["outcome"] == "HELD_FOR_REVIEW":
        initial_status = "HELD_FOR_REVIEW"
    else:
        initial_status = "READY_FOR_DISPATCH"

    now = _now_iso()
    case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"

    timeline: list[dict] = [
        {
            "event_id": _new_event_id("EVT"),
            "timestamp": now,
            "actor_id": "system",
            "actor_name": "VeriFlow Policy Gate (Simulated)",
            "action": "CASE_CREATED",
            "action_label": "Payment submitted for pre-settlement review",
            "reason": f"Submitted ${payment['amount_usd']:,.2f} {payment['currency']} to {payment['recipient_name']}.",
            "evidence_versions": {"ownership": ownership["version"], "screening": screening["version"]},
            "policy_version": policy["policy_version"],
            "valid_for_release": None,
        }
    ]

    if simulate_timeout:
        timeline.append(
            {
                "event_id": _new_event_id("EVT"),
                "timestamp": now,
                "actor_id": "system",
                "actor_name": "Ownership Verification Check (Simulated)",
                "action": "CHECK_FAILED_TIMEOUT",
                "action_label": "Ownership lookup timed out — check incomplete",
                "reason": ownership["summary"],
                "evidence_versions": {"ownership": ownership["version"], "screening": screening["version"]},
                "policy_version": policy["policy_version"],
                "valid_for_release": None,
            }
        )

    if policy["triggered_rules"]:
        timeline.append(
            {
                "event_id": _new_event_id("EVT"),
                "timestamp": now,
                "actor_id": "system",
                "actor_name": "VeriFlow Policy Gate (Simulated)",
                "action": "POLICY_EVALUATED",
                "action_label": policy["outcome_label"],
                "reason": "; ".join(r["rule_id"] for r in policy["triggered_rules"]),
                "evidence_versions": {"ownership": ownership["version"], "screening": screening["version"]},
                "policy_version": policy["policy_version"],
                "valid_for_release": None,
            }
        )

    case_title = (
        f"Custom Threshold Check (${payment['amount_usd']:,.0f})"
        if scenario_id == "custom"
        else cfg["title"]
    )
    state = {
        "case_id": case_id,
        "session_id": session_id,
        "scenario_id": scenario_id,
        "title": case_title,
        "created_at": now,
        "updated_at": now,
        "status": initial_status,
        "funds_dispatched": False,
        "dispatch_record": None,
        "stale_approval_notice": None,
        "requires_fresh_approval": False,
        "payment": payment,
        "policy": policy,
        "evidence": {
            "ownership": ownership,
            "ownership_history": [ownership],
            "screening": screening,
            "screening_history": [screening],
            "instruction_and_market": instruction_market,
        },
        "active_recommendation": None,
        "active_approval": None,
        "approval_history": [],
        "timeline": timeline,
        "actors": SIMULATED_ACTORS,
    }

    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def list_review_cases(session_id: str, db_path: Path = REVIEW_DB_PATH) -> list[dict]:
    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            rows = conn.fetchall(
                "SELECT state_json FROM review_cases WHERE session_id = ? ORDER BY updated_at DESC",
                (session_id,),
            )
            return [json.loads(r["state_json"]) for r in rows]
        finally:
            conn.close()


def get_review_case(session_id: str, case_id: str, db_path: Path = REVIEW_DB_PATH) -> dict:
    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            return _load_case_row(conn, session_id, case_id)
        finally:
            conn.close()


def _invalidate_prior_authorizations(
    state: dict,
    reason_code: str,
    notice: str,
) -> bool:
    """Mark any active recommendation/approval as stale while preserving full timeline history."""
    had_prior = bool(state.get("active_approval") or state.get("active_recommendation"))
    if state.get("active_approval"):
        prior_app = dict(state["active_approval"])
        prior_app["valid_for_release"] = False
        prior_app["invalidated_at"] = _now_iso()
        prior_app["invalidated_reason"] = reason_code
        state["approval_history"].append(prior_app)
        app_ev_id = prior_app["event_id"]
        for ev in state["timeline"]:
            if ev["event_id"] == app_ev_id:
                ev["valid_for_release"] = False
                ev["invalidated_reason"] = reason_code
        state["active_approval"] = None

    if state.get("active_recommendation"):
        rec_ev_id = state["active_recommendation"]["event_id"]
        for ev in state["timeline"]:
            if ev["event_id"] == rec_ev_id:
                ev["valid_for_release"] = False
                ev["invalidated_reason"] = reason_code
        state["active_recommendation"] = None

    if had_prior:
        state["stale_approval_notice"] = notice
        state["requires_fresh_approval"] = True
    return had_prior


def record_reviewer_action(
    session_id: str,
    case_id: str,
    actor_id: str,
    action: str,
    reason: str,
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Record a reviewer disposition with required reason and backend-enforced dual control."""
    if actor_id not in SIMULATED_ACTORS:
        raise ValueError(f"Unknown simulated actor '{actor_id}'.")
    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise ValueError("A written reason is required for every reviewer action.")

    normalized_action = action.strip().lower()
    if normalized_action not in {
        "request_evidence",
        "reject_payment",
        "recommend_release",
        "approve_release",
        "resolve_screening_match",
    }:
        raise ValueError(f"Unsupported reviewer action '{action}'.")

    actor = SIMULATED_ACTORS[actor_id]

    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            state = _load_case_row(conn, session_id, case_id, for_update=True)

            if state["funds_dispatched"]:
                raise ConflictError("Simulated dispatch has already been recorded for this case.")
            if state["status"] == "REJECTED" and normalized_action != "request_evidence":
                raise ConflictError("Case was already rejected and cannot proceed.")

            now = _now_iso()
            ev_ver = _evidence_versions_dict(state)
            pol_ver = state["policy"]["policy_version"]

            if normalized_action == "request_evidence":
                state["timeline"].append(
                    {
                        "event_id": _new_event_id("REQ"),
                        "timestamp": now,
                        "actor_id": actor_id,
                        "actor_name": actor["label"],
                        "action": "EVIDENCE_REQUESTED",
                        "action_label": "Additional evidence requested",
                        "reason": cleaned_reason,
                        "evidence_versions": ev_ver,
                        "policy_version": pol_ver,
                        "valid_for_release": None,
                    }
                )
                if state["status"] not in {"BLOCKED", "SIMULATED_DISPATCHED"}:
                    state["status"] = "HELD_FOR_REVIEW"

            elif normalized_action == "reject_payment":
                _invalidate_prior_authorizations(
                    state,
                    reason_code="REJECTED_BY_REVIEWER",
                    notice="Payment was rejected by reviewer. No payment was sent in this simulation.",
                )
                state["status"] = "REJECTED"
                state["timeline"].append(
                    {
                        "event_id": _new_event_id("REJ"),
                        "timestamp": now,
                        "actor_id": actor_id,
                        "actor_name": actor["label"],
                        "action": "PAYMENT_REJECTED",
                        "action_label": "Payment rejected",
                        "reason": cleaned_reason,
                        "evidence_versions": ev_ver,
                        "policy_version": pol_ver,
                        "valid_for_release": False,
                    }
                )

            elif normalized_action == "resolve_screening_match":
                scr = state["evidence"]["screening"]
                if scr["status"] != "potential_match":
                    raise ConflictError("No unresolved potential screening match to clear.")
                updated_scr = dict(scr)
                updated_scr["status"] = "resolved_false_positive"
                updated_scr["summary"] = (
                    f"Potential match in screening v{scr['version']} cleared as false positive by {actor['name']}."
                )
                updated_scr["resolved_at"] = now
                updated_scr["resolved_by"] = actor["label"]
                updated_scr["resolution_note"] = cleaned_reason
                state["evidence"]["screening"] = updated_scr
                # Update latest entry in screening_history to retain audit note while keeping v1 separate
                if state["evidence"]["screening_history"]:
                    state["evidence"]["screening_history"][-1] = updated_scr

                state["policy"] = _evaluate_case_policy(state)
                state["stale_approval_notice"] = (
                    "Screening match resolved. A fresh recommendation and separate approver sign-off are still required before simulated dispatch."
                    if state["requires_fresh_approval"] or state["policy"]["outcome"] == "HELD_FOR_REVIEW"
                    else None
                )
                state["status"] = (
                    "BLOCKED"
                    if state["policy"]["outcome"] == "BLOCKED"
                    else "HELD_FOR_REVIEW"
                )
                state["timeline"].append(
                    {
                        "event_id": _new_event_id("RES"),
                        "timestamp": now,
                        "actor_id": actor_id,
                        "actor_name": actor["label"],
                        "action": "SCREENING_MATCH_RESOLVED",
                        "action_label": f"Screening v{scr['version']} potential match resolved",
                        "reason": cleaned_reason,
                        "evidence_versions": ev_ver,
                        "policy_version": state["policy"]["policy_version"],
                        "valid_for_release": None,
                    }
                )

            elif normalized_action == "recommend_release":
                if state["policy"]["outcome"] == "BLOCKED":
                    raise ConflictError(
                        "Cannot recommend release for a hard-stopped payment (BLOCKED)."
                    )
                if state["evidence"]["ownership"]["status"] != "completed":
                    raise ConflictError(
                        "Cannot recommend release while the ownership verification check is incomplete."
                    )
                if state["evidence"]["screening"]["status"] in {
                    "potential_match",
                    "check_failed",
                    "not_checked",
                    "confirmed_sanctions_hit",
                }:
                    raise ConflictError(
                        "Cannot recommend release while screening requires review or is incomplete."
                    )

                # Supersede any stale approval notice once fresh workflow starts
                rec_id = _new_event_id("REC")
                snap = _binding_snapshot(state)
                state["active_recommendation"] = {
                    "event_id": rec_id,
                    "actor_id": actor_id,
                    "actor_name": actor["label"],
                    "reason": cleaned_reason,
                    "timestamp": now,
                    "bound_snapshot": snap,
                }
                state["active_approval"] = None
                state["stale_approval_notice"] = None
                state["status"] = "PENDING_APPROVAL"
                state["timeline"].append(
                    {
                        "event_id": rec_id,
                        "timestamp": now,
                        "actor_id": actor_id,
                        "actor_name": actor["label"],
                        "action": "RELEASE_RECOMMENDED",
                        "action_label": "Release recommended (awaiting separate approver)",
                        "reason": cleaned_reason,
                        "evidence_versions": ev_ver,
                        "policy_version": pol_ver,
                        "valid_for_release": True,
                    }
                )

            elif normalized_action == "approve_release":
                if actor["role"] != "approver":
                    raise PermissionError(
                        f"Actor '{actor['name']}' has role '{actor['role']}' and cannot authorize final release."
                    )
                rec = state.get("active_recommendation")
                if rec is None:
                    raise ConflictError(
                        "A release recommendation must be recorded before a second reviewer can approve."
                    )
                if rec["actor_id"] == actor_id:
                    raise PermissionError(
                        "Dual-control violation: the same actor cannot approve their own release recommendation."
                    )
                if state["policy"]["outcome"] == "BLOCKED":
                    raise ConflictError("Cannot approve a hard-stopped payment.")
                if state["evidence"]["ownership"]["status"] != "completed":
                    raise ConflictError("Cannot approve while ownership verification is incomplete.")
                if state["evidence"]["screening"]["status"] in {
                    "potential_match",
                    "check_failed",
                    "not_checked",
                    "confirmed_sanctions_hit",
                }:
                    raise ConflictError("Cannot approve while screening requires review or is incomplete.")

                app_id = _new_event_id("APR")
                snap = _binding_snapshot(state)
                state["active_approval"] = {
                    "event_id": app_id,
                    "actor_id": actor_id,
                    "actor_name": actor["label"],
                    "recommended_by": rec["actor_id"],
                    "recommended_by_name": rec["actor_name"],
                    "recommendation_event_id": rec["event_id"],
                    "reason": cleaned_reason,
                    "timestamp": now,
                    "valid_for_release": True,
                    "bound_snapshot": snap,
                }
                state["requires_fresh_approval"] = False
                state["stale_approval_notice"] = None
                state["status"] = "APPROVED_FOR_DISPATCH"
                state["timeline"].append(
                    {
                        "event_id": app_id,
                        "timestamp": now,
                        "actor_id": actor_id,
                        "actor_name": actor["label"],
                        "action": "RELEASE_APPROVED",
                        "action_label": "Release authorized by separate approver",
                        "reason": cleaned_reason,
                        "evidence_versions": ev_ver,
                        "policy_version": pol_ver,
                        "valid_for_release": True,
                        "bound_snapshot": snap,
                    }
                )

            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def simulate_screening_v2(
    session_id: str,
    case_id: str,
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Inject a v2 screening update containing a potential match and invalidate any prior approval."""
    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            state = _load_case_row(conn, session_id, case_id, for_update=True)

            if state["funds_dispatched"]:
                raise ConflictError("Simulated dispatch already occurred; cannot re-screen pre-dispatch.")

            prev_scr = state["evidence"]["screening"]
            next_version = int(prev_scr["version"]) + 1
            now = _now_iso()

            new_scr = {
                "version": next_version,
                "status": "potential_match",
                "source_type": "simulated_response",
                "source_label": "Simulated screening update (v2 watchlist delta)",
                "checked_at": now,
                "summary": f"Potential alias match flagged in screening v{next_version}: 'Meridian Harbor Advisory (KY)' matches recipient naming pattern.",
                "matched_subject": "Meridian Harbor Advisory Ltd (Demo Watchlist Alias)",
                "confidence": "Medium (68% name similarity) — manual review required",
                "uncertainty": "Simulated post-approval screening delta; requires reviewer comparison against v1 before release.",
                "resolved_at": None,
                "resolution_note": None,
            }

            state["evidence"]["screening"] = new_scr
            state["evidence"]["screening_history"].append(new_scr)
            state["policy"] = _evaluate_case_policy(state)

            notice = (
                f"Release paused. This approval was based on screening result v{prev_scr['version']}. "
                f"Result v{next_version} requires review. No payment was sent in this simulation."
            )
            had_prior = _invalidate_prior_authorizations(
                state,
                reason_code=f"SCREENING_V{next_version}_POTENTIAL_MATCH",
                notice=notice,
            )
            if not had_prior:
                state["stale_approval_notice"] = (
                    f"New screening result v{next_version} requires review before release. No payment was sent in this simulation."
                )

            state["status"] = "HELD_FOR_REVIEW"
            state["timeline"].append(
                {
                    "event_id": _new_event_id("SCR"),
                    "timestamp": now,
                    "actor_id": "system",
                    "actor_name": "Screening Feed (Simulated Update)",
                    "action": "SCREENING_RESULT_UPDATED",
                    "action_label": f"Screening v{next_version} returned potential match"
                    + (" — prior approval invalidated" if had_prior else ""),
                    "reason": notice,
                    "evidence_versions": _evidence_versions_dict(state),
                    "policy_version": state["policy"]["policy_version"],
                    "valid_for_release": None,
                }
            )

            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def create_review_case_from_policy_lab(
    session_id: str,
    payment_id: str,
    policy_b_config: dict | None = None,
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Escalate a synthetic Policy Lab payment into a persisted dual-control review case."""
    from src.policy_lab import get_payment_case_comparison

    comp = get_payment_case_comparison(payment_id, policy_b_config=policy_b_config)
    inp = comp["payment"]
    now = _now_iso()

    payment = {
        "amount_usd": round(float(inp["amount_usd"]), 2),
        "currency": str(inp["currency"]),
        "recipient_id": str(inp["supplier_id"]),
        "recipient_name": str(inp["supplier_name"]),
        "destination_country": str(inp["destination_country"]),
        "prior_destination_account": str(inp["prior_destination_account"]),
        "destination_account": str(inp["destination_account"]),
        "stated_reason": str(inp["stated_reason"]),
    }

    ownership = _build_synthetic_ownership_evidence(
        recipient_id=payment["recipient_id"],
        recipient_name=payment["recipient_name"],
        country=payment["destination_country"],
        intermediary_count=int(inp.get("intermediary_count") or 0),
        dataset_version=str(comp["dataset_version"]),
        version=1,
    )

    raw_scr = str(inp.get("screening_status") or "no_match")
    if raw_scr == "potential_match":
        screening = {
            "version": 1,
            "status": "potential_match",
            "source_type": "demo_fixture",
            "source_label": f"Policy Lab screening fixture ({comp['dataset_version']})",
            "checked_at": now,
            "summary": "Potential alias match flagged in Policy Lab demo screening data.",
            "matched_subject": f"{payment['recipient_name']} (Demo Watchlist Alias)",
            "confidence": "Medium — manual review required",
            "uncertainty": "Synthetic Policy Lab fixture only; not a live government list.",
            "resolved_at": None,
            "resolution_note": None,
        }
    elif raw_scr == "check_failed":
        screening = {
            "version": 1,
            "status": "check_failed",
            "source_type": "simulated_response",
            "source_label": f"Simulated screening failure ({comp['dataset_version']})",
            "checked_at": now,
            "summary": "Screening lookup timed out or failed in Policy Lab fixture. Required check incomplete.",
            "matched_subject": None,
            "confidence": None,
            "uncertainty": "Required screening check did not complete.",
            "resolved_at": None,
            "resolution_note": None,
        }
    else:
        screening = {
            "version": 1,
            "status": "no_match",
            "source_type": "demo_fixture",
            "source_label": f"Policy Lab screening fixture ({comp['dataset_version']})",
            "checked_at": now,
            "summary": "No match in demo screening data",
            "matched_subject": None,
            "confidence": None,
            "uncertainty": "Checked against static Policy Lab fixtures only; not connected to live OFAC/UN/UK OFSI feeds.",
            "resolved_at": None,
            "resolution_note": None,
        }

    bank_status = str(inp.get("bank_change_verification_status") or "not_applicable")
    bank_verification = {
        "version": 1,
        "changed": bool(inp.get("bank_details_changed", False)),
        "status": bank_status,
        "prior_destination_account": payment["prior_destination_account"],
        "submitted_destination_account": payment["destination_account"],
        "checked_at": inp.get("verification_checked_at") or now,
        "source_type": "demo_fixture",
        "source_label": f"Policy Lab synthetic bank-change log ({comp['dataset_version']})",
        "summary": str(inp.get("verification_detail") or "Bank-change status loaded from Policy Lab fixture."),
        "verified_by": None,
        "verification_note": None,
    }

    instruction_market = _build_instruction_market_evidence(payment["stated_reason"], False)

    state: dict = {
        "case_id": f"CASE-{uuid.uuid4().hex[:8].upper()}",
        "session_id": session_id,
        "scenario_id": "policy_lab_escalation",
        "title": f"Policy Lab Escalation · {inp['payment_id']} ({payment['recipient_name']})",
        "created_at": now,
        "updated_at": now,
        "status": "HELD_FOR_REVIEW",
        "funds_dispatched": False,
        "dispatch_record": None,
        "stale_approval_notice": None,
        "requires_fresh_approval": False,
        "source_context": {
            "origin": "policy_lab",
            "payment_id": str(inp["payment_id"]),
            "dataset_version": str(comp["dataset_version"]),
            "policy_b_config": dict(comp.get("policy_b_config") or {}),
            "policy_b_is_tuned": bool(comp.get("policy_b_is_tuned", False)),
            "policy_a_decision": comp["decision_change"]["policy_a_decision"],
            "policy_b_decision": comp["decision_change"]["policy_b_decision"],
            "decision_change_summary": comp["decision_change"]["summary"],
        },
        "payment": payment,
        "policy": {},
        "evidence": {
            "ownership": ownership,
            "ownership_history": [ownership],
            "screening": screening,
            "screening_history": [screening],
            "bank_verification": bank_verification,
            "bank_verification_history": [bank_verification],
            "instruction_and_market": instruction_market,
        },
        "active_recommendation": None,
        "active_approval": None,
        "approval_history": [],
        "timeline": [],
        "actors": SIMULATED_ACTORS,
    }

    policy = _evaluate_case_policy(state)
    state["policy"] = policy
    if policy["outcome"] == "BLOCKED":
        state["status"] = "BLOCKED"
    elif policy["outcome"] == "HELD_FOR_REVIEW":
        state["status"] = "HELD_FOR_REVIEW"
    else:
        state["status"] = "READY_FOR_DISPATCH"

    ev_ver = _evidence_versions_dict(state)
    state["timeline"].append(
        {
            "event_id": _new_event_id("EVT"),
            "timestamp": now,
            "actor_id": "system",
            "actor_name": "Policy Lab Escalation Bridge (Simulated)",
            "action": "CASE_CREATED",
            "action_label": f"Escalated from Policy Lab ({inp['payment_id']})",
            "reason": (
                f"Escalated ${payment['amount_usd']:,.2f} {payment['currency']} to {payment['recipient_name']} "
                f"({comp['decision_change']['summary']}) using {policy['policy_version']}."
            ),
            "evidence_versions": ev_ver,
            "policy_version": policy["policy_version"],
            "valid_for_release": None,
        }
    )

    if policy["triggered_rules"]:
        state["timeline"].append(
            {
                "event_id": _new_event_id("EVT"),
                "timestamp": now,
                "actor_id": "system",
                "actor_name": "VeriFlow Policy Gate (Simulated)",
                "action": "POLICY_EVALUATED",
                "action_label": policy["outcome_label"],
                "reason": "; ".join(r["rule_id"] for r in policy["triggered_rules"]),
                "evidence_versions": ev_ver,
                "policy_version": policy["policy_version"],
                "valid_for_release": None,
            }
        )

    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def complete_bank_verification(
    session_id: str,
    case_id: str,
    actor_id: str,
    verification_note: str,
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Record simulated out-of-band bank callback verification (v+1) preserving prior attempts."""
    if actor_id not in SIMULATED_ACTORS:
        raise ValueError(f"Unknown simulated actor '{actor_id}'.")
    cleaned_note = (verification_note or "").strip()
    if not cleaned_note:
        raise ValueError("A verification callback note is required.")

    actor = SIMULATED_ACTORS[actor_id]

    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            state = _load_case_row(conn, session_id, case_id, for_update=True)

            if state["funds_dispatched"]:
                raise ConflictError("Simulated dispatch has already been recorded for this case.")
            if state["status"] == "REJECTED":
                raise ConflictError("Case was already rejected and cannot proceed.")

            prev_bv = state["evidence"].get("bank_verification")
            if prev_bv is None:
                raise ConflictError("This review case does not have a pending bank-change check.")
            if prev_bv.get("status") not in {"not_verified", "verification_failed"}:
                raise ConflictError(
                    f"Bank-change status is '{prev_bv.get('status')}' and does not require callback verification."
                )

            now = _now_iso()
            next_version = int(prev_bv["version"]) + 1
            new_bv = {
                "version": next_version,
                "changed": True,
                "status": "verified",
                "prior_destination_account": prev_bv["prior_destination_account"],
                "submitted_destination_account": prev_bv["submitted_destination_account"],
                "checked_at": now,
                "source_type": "simulated_response",
                "source_label": "Simulated out-of-band supplier callback",
                "summary": (
                    f"Out-of-band callback verified destination account "
                    f"{prev_bv['submitted_destination_account']}: {cleaned_note}"
                ),
                "verified_by": actor["label"],
                "verification_note": cleaned_note,
            }

            state["evidence"]["bank_verification"] = new_bv
            state["evidence"].setdefault("bank_verification_history", [prev_bv]).append(new_bv)

            if state.get("active_approval") or state.get("active_recommendation"):
                _invalidate_prior_authorizations(
                    state,
                    reason_code=f"BANK_VERIFICATION_V{next_version}_UPDATED",
                    notice="Bank verification evidence updated; fresh recommendation and approval are required before release.",
                )

            state["policy"] = _evaluate_case_policy(state)
            state["status"] = (
                "BLOCKED"
                if state["policy"]["outcome"] == "BLOCKED"
                else "HELD_FOR_REVIEW"
            )
            state["timeline"].append(
                {
                    "event_id": _new_event_id("BNK"),
                    "timestamp": now,
                    "actor_id": actor_id,
                    "actor_name": actor["label"],
                    "action": "BANK_VERIFICATION_COMPLETED",
                    "action_label": f"Out-of-band bank verification completed (v{next_version}); prior state preserved",
                    "reason": cleaned_note,
                    "evidence_versions": _evidence_versions_dict(state),
                    "policy_version": state["policy"]["policy_version"],
                    "valid_for_release": None,
                }
            )

            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def update_payment_terms(
    session_id: str,
    case_id: str,
    amount_usd: float | None = None,
    currency: str | None = None,
    destination_country: str | None = None,
    destination_account: str | None = None,
    reason: str = "Payment parameters modified",
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Modify material payment fields; automatically invalidates any prior approval if bound fields change."""
    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            state = _load_case_row(conn, session_id, case_id, for_update=True)

            if state["funds_dispatched"]:
                raise ConflictError("Simulated dispatch already occurred; payment terms are locked.")

            payment = dict(state["payment"])
            changes: list[str] = []

            if amount_usd is not None:
                amt = round(float(amount_usd), 2)
                if amt <= 0:
                    raise ValueError("Payment amount must be greater than zero.")
                if amt != round(float(payment["amount_usd"]), 2):
                    changes.append(f"amount ${payment['amount_usd']:,.2f} -> ${amt:,.2f}")
                    payment["amount_usd"] = amt

            if currency is not None:
                ccy = currency.upper().strip()
                if ccy and ccy != payment["currency"]:
                    changes.append(f"currency {payment['currency']} -> {ccy}")
                    payment["currency"] = ccy

            if destination_country is not None:
                dest = destination_country.upper().strip()
                if dest and dest != payment["destination_country"]:
                    changes.append(f"destination {payment['destination_country']} -> {dest}")
                    payment["destination_country"] = dest

            dest_account_changed = False
            old_dest_account = payment["destination_account"]
            if destination_account is not None:
                acct = destination_account.strip()
                if acct and acct != payment["destination_account"]:
                    changes.append(f"account {payment['destination_account']} -> {acct}")
                    payment["destination_account"] = acct
                    dest_account_changed = True

            if not changes:
                conn.commit()
                return state

            state["payment"] = payment
            if dest_account_changed and state["evidence"].get("bank_verification") is not None:
                prev_bv = state["evidence"]["bank_verification"]
                next_bv_ver = int(prev_bv["version"]) + 1
                new_bv = {
                    "version": next_bv_ver,
                    "changed": True,
                    "status": "not_verified",
                    "prior_destination_account": prev_bv.get("prior_destination_account", old_dest_account),
                    "submitted_destination_account": payment["destination_account"],
                    "checked_at": _now_iso(),
                    "source_type": "simulated_response",
                    "source_label": "Post-submission payment terms update",
                    "summary": (
                        f"Destination account modified post-submission ({old_dest_account} -> "
                        f"{payment['destination_account']}); independent bank verification reset to 'not_verified'."
                    ),
                    "verified_by": None,
                    "verification_note": None,
                }
                state["evidence"]["bank_verification"] = new_bv
                state["evidence"].setdefault("bank_verification_history", [prev_bv]).append(new_bv)

            state["policy"] = _evaluate_case_policy(state)

            notice = (
                "Release paused. Material payment details changed after approval ("
                + ", ".join(changes)
                + "). Fresh approval is required. No payment was sent in this simulation."
            )
            had_prior = _invalidate_prior_authorizations(
                state,
                reason_code="MATERIAL_PAYMENT_CHANGE",
                notice=notice,
            )

            if had_prior or state["policy"]["outcome"] == "HELD_FOR_REVIEW":
                state["status"] = "HELD_FOR_REVIEW"
            elif state["policy"]["outcome"] == "BLOCKED":
                state["status"] = "BLOCKED"
            else:
                state["status"] = "READY_FOR_DISPATCH"

            state["timeline"].append(
                {
                    "event_id": _new_event_id("MOD"),
                    "timestamp": _now_iso(),
                    "actor_id": "system",
                    "actor_name": "Pre-Dispatch Binding Guard",
                    "action": "PAYMENT_TERMS_UPDATED",
                    "action_label": "Payment details updated"
                    + (" — prior approval invalidated" if had_prior else ""),
                    "reason": f"{reason.strip()} ({', '.join(changes)})",
                    "evidence_versions": _evidence_versions_dict(state),
                    "policy_version": state["policy"]["policy_version"],
                    "valid_for_release": None,
                }
            )

            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def retry_ownership_verification(
    session_id: str,
    case_id: str,
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Retry a failed/timed-out ownership verification while preserving the prior failure in history & timeline."""
    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            state = _load_case_row(conn, session_id, case_id, for_update=True)

            prev_own = state["evidence"]["ownership"]
            next_version = int(prev_own["version"]) + 1
            new_own = _extract_ownership_evidence(
                state["payment"]["recipient_id"], version=next_version
            )

            state["evidence"]["ownership"] = new_own
            state["evidence"]["ownership_history"].append(new_own)
            state["policy"] = _evaluate_case_policy(state)

            if state["policy"]["outcome"] == "BLOCKED":
                state["status"] = "BLOCKED"
            elif state["policy"]["outcome"] == "HELD_FOR_REVIEW":
                state["status"] = "HELD_FOR_REVIEW"
            elif state["active_approval"] and state["active_approval"].get("valid_for_release"):
                state["status"] = "APPROVED_FOR_DISPATCH"
            else:
                state["status"] = "READY_FOR_DISPATCH"

            state["timeline"].append(
                {
                    "event_id": _new_event_id("RET"),
                    "timestamp": _now_iso(),
                    "actor_id": "system",
                    "actor_name": "Ownership Verification Check (Simulated Retry)",
                    "action": "VERIFICATION_RETRIED_SUCCEEDED",
                    "action_label": f"Ownership retry succeeded (v{next_version}); prior timeout preserved",
                    "reason": f"Recovered ownership chain ({new_own['reconciled_label']}). Prior v{prev_own['version']} timeout remains logged.",
                    "evidence_versions": _evidence_versions_dict(state),
                    "policy_version": state["policy"]["policy_version"],
                    "valid_for_release": None,
                }
            )

            _save_case_row(conn, state)
            conn.commit()
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def record_simulated_dispatch(
    session_id: str,
    case_id: str,
    actor_id: str = "approver_david",
    db_path: Path = REVIEW_DB_PATH,
) -> dict:
    """Atomically re-verify all approval bindings and record at most one simulated dispatch."""
    if actor_id not in SIMULATED_ACTORS:
        raise ValueError(f"Unknown simulated actor '{actor_id}'.")

    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            existing = conn.fetchone(
                "SELECT * FROM simulated_dispatches WHERE case_id = ? AND session_id = ?",
                (case_id, session_id),
            )
            state = _load_case_row(conn, session_id, case_id, for_update=True)

            if existing is not None:
                # Guarantee at most one simulated dispatch row and clean idempotent return
                state["idempotent_replay"] = True
                conn.commit()
                return state

            if state["policy"]["outcome"] == "BLOCKED" or state["status"] == "REJECTED":
                raise ConflictError("Blocked or rejected payments cannot be dispatched.")

            # Re-verify evidence completeness directly against current stored state
            if state["evidence"]["ownership"]["status"] != "completed":
                raise ConflictError("Cannot dispatch: ownership check is incomplete.")
            if state["evidence"]["screening"]["status"] not in {
                "no_match",
                "resolved_false_positive",
            }:
                state["status"] = "HELD_FOR_REVIEW"
                _save_case_row(conn, state)
                conn.commit()
                raise ConflictError(
                    "Release blocked at dispatch gate: current screening state requires review."
                )

            approval_ev_id = "CLEARED-NO-HOLD"
            requires_approval = (
                state["policy"]["outcome"] == "HELD_FOR_REVIEW"
                or bool(state.get("requires_fresh_approval"))
                or bool(state.get("approval_history"))
                or state["status"] in {"HELD_FOR_REVIEW", "PENDING_APPROVAL", "APPROVED_FOR_DISPATCH"}
            )

            if requires_approval:
                app = state.get("active_approval")
                if not app or not app.get("valid_for_release"):
                    state["status"] = "HELD_FOR_REVIEW"
                    _save_case_row(conn, state)
                    conn.commit()
                    raise ConflictError(
                        "No valid release approval is active. Approval was missing, stale, or invalidated."
                    )
                if app["recommended_by"] == app["actor_id"]:
                    raise ConflictError("Invalid dual-control approval: recommender equals approver.")

                current_snap = _binding_snapshot(state)
                if app.get("bound_snapshot") != current_snap:
                    notice = (
                        "Release paused. Stored approval snapshot no longer matches current payment or evidence versions. "
                        "No payment was sent in this simulation."
                    )
                    _invalidate_prior_authorizations(
                        state,
                        reason_code="SNAPSHOT_MISMATCH_AT_DISPATCH",
                        notice=notice,
                    )
                    state["status"] = "HELD_FOR_REVIEW"
                    state["timeline"].append(
                        {
                            "event_id": _new_event_id("BLK"),
                            "timestamp": _now_iso(),
                            "actor_id": "system",
                            "actor_name": "Pre-Dispatch Binding Guard",
                            "action": "DISPATCH_BLOCKED_STALE_APPROVAL",
                            "action_label": "Dispatch blocked by pre-dispatch verification",
                            "reason": notice,
                            "evidence_versions": _evidence_versions_dict(state),
                            "policy_version": state["policy"]["policy_version"],
                            "valid_for_release": False,
                        }
                    )
                    _save_case_row(conn, state)
                    conn.commit()
                    raise ConflictError(notice)
                approval_ev_id = app["event_id"]

            now = _now_iso()
            dispatch_id = f"SIM-DSP-{uuid.uuid4().hex[:8].upper()}"
            dispatch_record = {
                "dispatch_id": dispatch_id,
                "simulated": True,
                "real_money_moved": False,
                "approval_event_id": approval_ev_id,
                "dispatched_by": SIMULATED_ACTORS[actor_id]["label"],
                "dispatched_at": now,
                "bound_snapshot": _binding_snapshot(state),
            }

            conn.execute(
                """
                INSERT INTO simulated_dispatches (
                    case_id, session_id, dispatch_id, approval_event_id, payload_json, dispatched_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    session_id,
                    dispatch_id,
                    approval_ev_id,
                    json.dumps(dispatch_record),
                    now,
                ),
            )

            state["funds_dispatched"] = True
            state["dispatch_record"] = dispatch_record
            state["status"] = "SIMULATED_DISPATCHED"
            state["idempotent_replay"] = False
            state["timeline"].append(
                {
                    "event_id": dispatch_id,
                    "timestamp": now,
                    "actor_id": actor_id,
                    "actor_name": SIMULATED_ACTORS[actor_id]["label"],
                    "action": "SIMULATED_DISPATCH_RECORDED",
                    "action_label": "Simulated dispatch recorded (no real money moved)",
                    "reason": (
                        f"All bound inputs re-verified ({approval_ev_id}). "
                        "Simulated settlement logged cleanly."
                    ),
                    "evidence_versions": _evidence_versions_dict(state),
                    "policy_version": state["policy"]["policy_version"],
                    "valid_for_release": True,
                }
            )

            _save_case_row(conn, state)
            conn.commit()
            return state
        except StoreIntegrityError:
            # Concurrent race landed cleanly on primary key; fetch winner without creating a second dispatch
            conn.rollback()
            state = _load_case_row(conn, session_id, case_id)
            state["idempotent_replay"] = True
            return state
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def reset_review_session(session_id: str, db_path: Path = REVIEW_DB_PATH) -> dict:
    """Delete persisted review cases and dispatches strictly for session_id."""
    with _DB_LOCK:
        conn = _connect_review_db(db_path)
        try:
            conn.begin()
            cur_d = conn.execute(
                "DELETE FROM simulated_dispatches WHERE session_id = ?",
                (session_id,),
            )
            cur_c = conn.execute(
                "DELETE FROM review_cases WHERE session_id = ?",
                (session_id,),
            )
            conn.commit()
            return {
                "session_id": session_id,
                "deleted_cases": cur_c.rowcount,
                "deleted_dispatches": cur_d.rowcount,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
