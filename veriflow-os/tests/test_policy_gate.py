import re

from src.macro_gate import evaluate_risk_state
from src.policy_gate import (
    TransferIntent,
    evaluate_autonomous_transfer,
    run_adversarial_eval_suite,
)


def test_run_adversarial_eval_suite() -> None:
    summary = run_adversarial_eval_suite()

    assert summary["total_cases"] == 6
    assert summary["adversarial_block_recall"] == 1.0
    assert summary["clean_approval_rate"] == 1.0
    assert summary["receipt_integrity"] is True
    assert len(summary["results"]) == 6


def test_audit_receipt_hash_sensitivity() -> None:
    macro_normal = evaluate_risk_state(
        as_of_date="2026-12-04",
        yield_spread_10y2y=0.25,
        vix=16.5,
        source="unit_test",
    )

    intent_a = TransferIntent(
        intent_id="INT_HASH_01",
        agent_id="AGENT_TEST",
        sender_id="ENT_001",
        receiver_id="ENT_000",
        amount_usd=10_000.00,
        currency="USD",
        stated_reason="Standard vendor invoice",
    )
    intent_b = intent_a.model_copy(update={"amount_usd": 10_000.01})

    dec_a = evaluate_autonomous_transfer(intent_a, macro_override=macro_normal)
    dec_b = evaluate_autonomous_transfer(intent_b, macro_override=macro_normal)

    assert re.fullmatch(r"[0-9a-f]{64}", dec_a.audit_receipt_hash) is not None
    assert re.fullmatch(r"[0-9a-f]{64}", dec_b.audit_receipt_hash) is not None
    assert dec_a.audit_receipt_hash != dec_b.audit_receipt_hash
