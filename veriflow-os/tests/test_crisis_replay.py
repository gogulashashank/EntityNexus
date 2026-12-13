import json
import re

from fastapi.testclient import TestClient

from api import app
from src.crisis_replay import run_historical_crisis_replay
from src.export_bi import _default_eval_decisions
from src.merkle_auditor import commit_audit_batch
from src.policy_bundle import build_auditor_packet, get_policy_version_hash


def test_historical_crisis_replays_protect_cash() -> None:
    for crisis_id in ("covid_2020", "svb_2023", "carry_2024"):
        res = run_historical_crisis_replay(crisis_id=crisis_id, initial_pool_usd=5_000_000.0)
        assert res["crisis_id"] == crisis_id
        assert res["peak_vix"] > 25.0
        assert res["days_locked"] > 0
        assert res["lock_trigger_date"] is not None
        assert res["veriflow_final_cash_usd"] > res["static_final_cash_usd"]
        assert len(res["series"]) > 30


def test_policy_bundle_and_zero_pii_auditor_packet() -> None:
    policy_hash = get_policy_version_hash()
    assert re.fullmatch(r"[0-9a-f]{64}", policy_hash) is not None

    manifest_path = commit_audit_batch(_default_eval_decisions(), batch_id="BATCH-001")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    packet = build_auditor_packet(
        intent_id="INT_003",
        manifest=manifest,
        risk_state={"circuit_breaker_state": "NORMAL", "vix": 18.46},
    )
    assert packet["policy_version_hash"] == policy_hash
    assert packet["merkle_root"] == manifest["merkle_root"]
    assert "legal_name" not in json.dumps(packet)


def test_api_crisis_replay_and_audit_packet_endpoints() -> None:
    client = TestClient(app)

    replay_res = client.get("/api/crisis-replay?crisis_id=svb_2023&initial_pool=5000000")
    assert replay_res.status_code == 200
    assert replay_res.json()["crisis_id"] == "svb_2023"

    packet_res = client.get("/api/audit-packet/INT_003")
    assert packet_res.status_code == 200
    assert packet_res.json()["intent_id"] == "INT_003"
