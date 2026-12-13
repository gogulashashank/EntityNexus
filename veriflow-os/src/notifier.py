import os

import requests

from src.policy_gate import PolicyDecision


def dispatch_policy_alert(
    decision: PolicyDecision,
    topic: str | None = None,
    dry_run: bool = True,
) -> dict:
    """Dispatch or dry-run build an ntfy.sh alert for non-approved policy decisions."""
    if decision.decision == "APPROVE":
        return {"sent": False, "reason": "APPROVE_NO_ALERT"}

    target_topic = topic or os.getenv("NTFY_TOPIC", "veriflow-os-alerts-demo")
    url = f"https://ntfy.sh/{target_topic}"

    priority = "urgent" if decision.decision == "BLOCK" else "high"
    tags = "rotating_light,shield" if decision.decision == "BLOCK" else "warning"

    title = f"[{decision.decision}] Intent {decision.intent_id}"
    body = (
        f"Rules: {', '.join(decision.triggered_rules)} | "
        f"Macro: {decision.macro_state} | "
        f"Receipt: {decision.audit_receipt_hash[:12]}..."
    )
    headers = {"Title": title, "Priority": priority, "Tags": tags}

    if dry_run:
        return {
            "sent": False,
            "dry_run": True,
            "url": url,
            "headers": headers,
            "body": body,
        }

    resp = requests.post(
        url,
        data=body.encode("utf-8"),
        headers=headers,
        timeout=5,
    )
    return {
        "sent": resp.ok,
        "status_code": resp.status_code,
        "url": url,
    }
