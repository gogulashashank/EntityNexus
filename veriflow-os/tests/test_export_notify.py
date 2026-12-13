import pandas as pd

from config import EXPORT_DIR
from src.export_bi import export_veriflow_bi_tables
from src.notifier import dispatch_policy_alert
from src.policy_gate import PolicyDecision

EXPECTED_TABLES = [
    "fact_adversarial_eval",
    "fact_policy_decisions",
    "dim_entities_summary",
]


def test_dispatch_policy_alert_approve_and_block_dry_run() -> None:
    approve_decision = PolicyDecision(
        intent_id="INT_OK",
        decision="APPROVE",
        triggered_rules=[],
        macro_state="NORMAL",
        max_allowed_usd=250_000.0,
        topology_hash="a" * 32,
        cited_evidence={},
        audit_receipt_hash="b" * 64,
    )
    approve_res = dispatch_policy_alert(approve_decision, dry_run=True)
    assert approve_res == {"sent": False, "reason": "APPROVE_NO_ALERT"}

    block_decision = PolicyDecision(
        intent_id="INT_BLOCK",
        decision="BLOCK",
        triggered_rules=["HIDDEN_UBO_25PCT", "SANCTIONS_PROXIMITY_HIT"],
        macro_state="CIRCUIT_BREAKER",
        max_allowed_usd=0.0,
        topology_hash="c" * 32,
        cited_evidence={},
        audit_receipt_hash="d" * 64,
    )
    block_res = dispatch_policy_alert(block_decision, topic="test-topic", dry_run=True)
    assert block_res["sent"] is False
    assert block_res["dry_run"] is True
    assert block_res["url"] == "https://ntfy.sh/test-topic"
    assert block_res["headers"]["Priority"] == "urgent"
    assert block_res["headers"]["Tags"] == "rotating_light,shield"
    assert block_res["headers"]["Title"] == "[BLOCK] Intent INT_BLOCK"
    assert "HIDDEN_UBO_25PCT" in block_res["body"]


def test_export_veriflow_bi_tables() -> None:
    paths = export_veriflow_bi_tables()
    assert set(paths.keys()) == set(EXPECTED_TABLES)

    for table_name in EXPECTED_TABLES:
        parquet_path = EXPORT_DIR / f"{table_name}.parquet"
        csv_path = EXPORT_DIR / f"{table_name}.csv"

        assert paths[table_name] == parquet_path
        assert parquet_path.exists()
        assert csv_path.exists()

        df = pd.read_parquet(parquet_path)
        assert len(df) > 0
