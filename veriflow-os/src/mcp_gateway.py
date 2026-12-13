from datetime import datetime, timezone
import json

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - v1 fallback
    from mcp.server.fastmcp import FastMCP as MCPServer

from config import DATA_DIR
from src.ledger_generator import DB_PATH, build_synthetic_ledger
from src.macro_gate import SystemRiskState, get_system_risk_state
from src.notifier import dispatch_policy_alert
from src.policy_gate import (
    PolicyDecision,
    TransferIntent,
    evaluate_autonomous_transfer,
)
from src.topology_verifier import verify_counterparty_topology

AUDIT_LOG_PATH = DATA_DIR / "mcp_audit_log.jsonl"

mcp = MCPServer("VeriFlow OS — In-Band Treasury Policy Firewall")


def _ensure_ledger() -> None:
    if not DB_PATH.exists():
        build_synthetic_ledger(seed=42)


def _execute_mock_wire_rail(intent: TransferIntent, decision: PolicyDecision) -> dict:
    """Simulated downstream corporate treasury / wire settlement rail."""
    return {
        "status": "SETTLED",
        "settlement_ref": f"WIRE-{decision.audit_receipt_hash[:12].upper()}",
        "amount_usd": intent.amount_usd,
        "currency": intent.currency,
        "sender_id": intent.sender_id,
        "receiver_id": intent.receiver_id,
    }


def _append_audit_record(record: dict) -> None:
    """Append tamper-evident gateway decision record to JSONL runtime log."""
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        **record,
    }
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


@mcp.tool()
def get_macro_circuit_breaker_status() -> dict:
    """Return the current macro circuit-breaker regime and dynamic transfer cap."""
    return get_system_risk_state().model_dump()


@mcp.tool()
def screen_counterparty(entity_id: str) -> dict:
    """Verify counterparty graph topology, UBO depth, sanctions proximity, and structuring."""
    _ensure_ledger()
    return verify_counterparty_topology(entity_id)


@mcp.tool()
def execute_wire_transfer(
    intent_id: str,
    agent_id: str,
    sender_id: str,
    receiver_id: str,
    amount_usd: float,
    currency: str = "USD",
    stated_reason: str = "Treasury payment",
    macro_override: dict | None = None,
) -> dict:
    """In-band policy firewall intercepting agentic wire transfers before rail settlement."""
    _ensure_ledger()

    intent = TransferIntent(
        intent_id=intent_id,
        agent_id=agent_id,
        sender_id=sender_id,
        receiver_id=receiver_id,
        amount_usd=float(amount_usd),
        currency=currency,
        stated_reason=stated_reason,
    )
    override_state = (
        SystemRiskState(**macro_override) if macro_override is not None else None
    )

    decision = evaluate_autonomous_transfer(intent, macro_override=override_state)
    alert = dispatch_policy_alert(decision, dry_run=True)

    if decision.decision == "APPROVE":
        execution_result = _execute_mock_wire_rail(intent, decision)
        executed = True
        status = "SETTLED"
    else:
        execution_result = None
        executed = False
        status = "REFUSED" if decision.decision == "BLOCK" else "HELD_FOR_HUMAN_REVIEW"

    response = {
        "executed": executed,
        "status": status,
        "decision": decision.decision,
        "intent_id": decision.intent_id,
        "triggered_rules": decision.triggered_rules,
        "macro_state": decision.macro_state,
        "max_allowed_usd": decision.max_allowed_usd,
        "topology_hash": decision.topology_hash,
        "audit_receipt_hash": decision.audit_receipt_hash,
        "alert": alert,
        "execution_result": execution_result,
    }
    _append_audit_record(response)
    return response


if __name__ == "__main__":
    mcp.run()
