from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import uuid

from fastapi.testclient import TestClient

from api import app
from src.review_workbench import REVIEW_DB_PATH, create_review_case, record_simulated_dispatch

client = TestClient(app)


def _headers(session_id: str) -> dict[str, str]:
    return {"X-VeriFlow-Session": session_id}


def test_flagship_75k_explains_hold_and_records_no_dispatch() -> None:
    sid = f"test-flagship-{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k"},
    )
    assert res.status_code == 200
    case = res.json()["case"]

    assert case["status"] == "HELD_FOR_REVIEW"
    assert case["policy"]["outcome"] == "HELD_FOR_REVIEW"
    assert case["funds_dispatched"] is False
    assert "No payment was sent" in case["funds_status_label"]
    assert case["payment"]["amount_usd"] == 75_000.0
    assert case["payment"]["recipient_id"] == "ENT_264"

    rule_ids = [r["rule_id"] for r in case["policy"]["triggered_rules"]]
    assert "VF-OWN-01" in rule_ids

    own = case["evidence"]["ownership"]
    assert own["status"] == "completed"
    assert own["source_type"] == "demo_fixture"
    assert own["intermediary_count"] == 3
    assert own["link_count"] == 4
    assert own["reconciled_label"] == "3 intermediary companies · 4 ownership links"
    assert own["top_displayed_entity"]["is_verified_natural_person_ubo"] is False
    assert own["optional_economic_interest"]["estimated_pct"] == 31.2

    scr = case["evidence"]["screening"]
    assert scr["status"] == "no_match"
    assert scr["summary"] == "No match in demo screening data"


def test_vf_own_01_policy_boundaries() -> None:
    sid = f"test-bounds-{uuid.uuid4().hex[:8]}"

    # Hold intermediary count = 3 constant (ENT_264): test $49,999 vs $50,000
    below_amt = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k", "amount_usd": 49_999.0, "recipient_id": "ENT_264"},
    ).json()["case"]
    at_amt = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k", "amount_usd": 50_000.0, "recipient_id": "ENT_264"},
    ).json()["case"]

    assert below_amt["policy"]["outcome"] == "CLEARED"
    assert below_amt["policy"]["triggered_rules"] == []
    assert at_amt["policy"]["outcome"] == "HELD_FOR_REVIEW"
    assert [r["rule_id"] for r in at_amt["policy"]["triggered_rules"]] == ["VF-OWN-01"]

    # Hold amount = $75,000 constant: test 2 intermediaries (ENT_263) vs 3 intermediaries (ENT_264)
    two_hops = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k", "amount_usd": 75_000.0, "recipient_id": "ENT_263"},
    ).json()["case"]
    three_hops = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k", "amount_usd": 75_000.0, "recipient_id": "ENT_264"},
    ).json()["case"]

    assert two_hops["evidence"]["ownership"]["intermediary_count"] == 2
    assert two_hops["evidence"]["ownership"]["link_count"] == 3
    assert two_hops["policy"]["outcome"] == "CLEARED"

    assert three_hops["evidence"]["ownership"]["intermediary_count"] == 3
    assert three_hops["evidence"]["ownership"]["link_count"] == 4
    assert three_hops["policy"]["outcome"] == "HELD_FOR_REVIEW"


def test_dual_control_blocks_self_approval() -> None:
    sid = f"test-dual-{uuid.uuid4().hex[:8]}"
    case_id = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k"},
    ).json()["case"]["case_id"]

    # Empty reason rejected
    no_reason = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "   "},
    )
    assert no_reason.status_code == 400

    # Analyst recommends release
    rec = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "action": "recommend_release",
            "reason": "Verified offshore holding invoices and signed engagement letter.",
        },
    )
    assert rec.status_code == 200
    assert rec.json()["case"]["status"] == "PENDING_APPROVAL"

    # Analyst tries to approve their own recommendation -> 403
    self_app = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "action": "approve_release",
            "reason": "Self-approving",
        },
    )
    assert self_app.status_code == 403

    # Also test same actor when approver_david recommended AND approver_david tries to approve
    case_id_2 = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k"},
    ).json()["case"]["case_id"]
    rec_d = client.post(
        f"/api/review/cases/{case_id_2}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "approver_david",
            "action": "recommend_release",
            "reason": "David recommends first.",
        },
    )
    assert rec_d.status_code == 200
    self_app_d = client.post(
        f"/api/review/cases/{case_id_2}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "approver_david",
            "action": "approve_release",
            "reason": "David tries to approve own recommendation.",
        },
    )
    assert self_app_d.status_code == 403
    assert "cannot approve their own" in self_app_d.json()["detail"].lower()

    # Separate approver succeeds for first case
    app_ok = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "approver_david",
            "action": "approve_release",
            "reason": "Independent reviewer concurs with rationale.",
        },
    )
    assert app_ok.status_code == 200
    assert app_ok.json()["case"]["status"] == "APPROVED_FOR_DISPATCH"


def test_stale_approval_on_screening_v2_and_recovery() -> None:
    sid = f"test-stale-{uuid.uuid4().hex[:8]}"
    case_id = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k"},
    ).json()["case"]["case_id"]

    client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "v1 checks clear"},
    )
    app_res = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={"actor_id": "approver_david", "action": "approve_release", "reason": "Approved based on v1"},
    )
    assert app_res.status_code == 200
    app_ev_id = app_res.json()["case"]["active_approval"]["event_id"]

    # Simulate screening v2 potential match before dispatch
    v2_res = client.post(
        f"/api/review/cases/{case_id}/simulate-screening-v2",
        headers=_headers(sid),
    )
    assert v2_res.status_code == 200
    v2_case = v2_res.json()["case"]

    assert v2_case["status"] == "HELD_FOR_REVIEW"
    assert v2_case["funds_dispatched"] is False
    assert (
        v2_case["stale_approval_notice"]
        == "Release paused. This approval was based on screening result v1. Result v2 requires review. No payment was sent in this simulation."
    )
    assert len(v2_case["evidence"]["screening_history"]) == 2
    assert v2_case["evidence"]["screening_history"][0]["version"] == 1
    assert v2_case["evidence"]["screening_history"][1]["version"] == 2
    assert v2_case["evidence"]["screening_history"][1]["status"] == "potential_match"

    # Original approval preserved in timeline but marked invalid
    prior_events = [e for e in v2_case["timeline"] if e["event_id"] == app_ev_id]
    assert len(prior_events) == 1
    assert prior_events[0]["valid_for_release"] is False

    # Attempting dispatch with stale approval is blocked (409)
    dsp_blocked = client.post(
        f"/api/review/cases/{case_id}/dispatch",
        headers=_headers(sid),
        json={"actor_id": "approver_david"},
    )
    assert dsp_blocked.status_code == 409

    # Resolve screening match, obtain fresh recommendation + fresh approval, then dispatch succeeds
    res_match = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "action": "resolve_screening_match",
            "reason": "Confirmed entity numbers differ from watchlist alias.",
        },
    )
    assert res_match.status_code == 200
    client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "Re-recommending after v2 clear"},
    )
    client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={"actor_id": "approver_david", "action": "approve_release", "reason": "Fresh approval on v2"},
    )
    dsp_ok = client.post(
        f"/api/review/cases/{case_id}/dispatch",
        headers=_headers(sid),
        json={"actor_id": "approver_david"},
    )
    assert dsp_ok.status_code == 200
    assert dsp_ok.json()["case"]["status"] == "SIMULATED_DISPATCHED"
    assert dsp_ok.json()["case"]["funds_dispatched"] is True


def test_material_amount_or_destination_change_invalidates_approval() -> None:
    sid = f"test-mat-{uuid.uuid4().hex[:8]}"

    # Amount change invalidates approval
    c1 = client.post("/api/review/cases", headers=_headers(sid), json={"scenario_id": "flagship_75k"}).json()["case"]["case_id"]
    client.post(f"/api/review/cases/{c1}/actions", headers=_headers(sid), json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "r1"})
    client.post(f"/api/review/cases/{c1}/actions", headers=_headers(sid), json={"actor_id": "approver_david", "action": "approve_release", "reason": "a1"})
    upd_amt = client.post(
        f"/api/review/cases/{c1}/update-payment",
        headers=_headers(sid),
        json={"amount_usd": 45_000.0, "reason": "Downward invoice adjustment after approval"},
    )
    assert upd_amt.status_code == 200
    assert upd_amt.json()["case"]["status"] == "HELD_FOR_REVIEW"
    assert client.post(f"/api/review/cases/{c1}/dispatch", headers=_headers(sid), json={"actor_id": "approver_david"}).status_code == 409

    # Destination change invalidates approval
    c2 = client.post("/api/review/cases", headers=_headers(sid), json={"scenario_id": "flagship_75k"}).json()["case"]["case_id"]
    client.post(f"/api/review/cases/{c2}/actions", headers=_headers(sid), json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "r2"})
    client.post(f"/api/review/cases/{c2}/actions", headers=_headers(sid), json={"actor_id": "approver_david", "action": "approve_release", "reason": "a2"})
    upd_dest = client.post(
        f"/api/review/cases/{c2}/update-payment",
        headers=_headers(sid),
        json={"destination_country": "KY", "reason": "Destination changed post-approval"},
    )
    assert upd_dest.status_code == 200
    assert upd_dest.json()["case"]["status"] == "HELD_FOR_REVIEW"
    assert client.post(f"/api/review/cases/{c2}/dispatch", headers=_headers(sid), json={"actor_id": "approver_david"}).status_code == 409


def test_concurrent_and_duplicate_dispatch_records_at_most_one() -> None:
    sid = f"test-race-{uuid.uuid4().hex[:8]}"
    case_id = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "flagship_75k"},
    ).json()["case"]["case_id"]

    client.post(f"/api/review/cases/{case_id}/actions", headers=_headers(sid), json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "Recommend"})
    client.post(f"/api/review/cases/{case_id}/actions", headers=_headers(sid), json={"actor_id": "approver_david", "action": "approve_release", "reason": "Approve"})

    def fire_dispatch() -> str:
        res = client.post(
            f"/api/review/cases/{case_id}/dispatch",
            headers=_headers(sid),
            json={"actor_id": "approver_david"},
        )
        assert res.status_code == 200
        return res.json()["case"]["dispatch_record"]["dispatch_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(fire_dispatch)
        f2 = pool.submit(fire_dispatch)
        d1, d2 = f1.result(), f2.result()
    d3 = fire_dispatch()

    assert d1 == d2 == d3

    conn = sqlite3.connect(str(REVIEW_DB_PATH))
    try:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM simulated_dispatches WHERE case_id = ?",
            (case_id,),
        ).fetchone()[0]
    finally:
        conn.close()
    assert cnt == 1


def test_unchanged_valid_approval_permits_simulated_dispatch() -> None:
    sid = f"test-ok-dsp-{uuid.uuid4().hex[:8]}"
    case_id = client.post("/api/review/cases", headers=_headers(sid), json={"scenario_id": "flagship_75k"}).json()["case"]["case_id"]

    client.post(f"/api/review/cases/{case_id}/actions", headers=_headers(sid), json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "Supporting docs checked"})
    client.post(f"/api/review/cases/{case_id}/actions", headers=_headers(sid), json={"actor_id": "approver_david", "action": "approve_release", "reason": "Second-line sign-off"})

    dsp = client.post(
        f"/api/review/cases/{case_id}/dispatch",
        headers=_headers(sid),
        json={"actor_id": "approver_david"},
    )
    assert dsp.status_code == 200
    case = dsp.json()["case"]
    assert case["status"] == "SIMULATED_DISPATCHED"
    assert case["funds_dispatched"] is True
    assert case["dispatch_record"]["simulated"] is True
    assert case["dispatch_record"]["real_money_moved"] is False


def test_ownership_timeout_held_and_retry_preserves_failure() -> None:
    sid = f"test-timeout-{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "ownership_timeout"},
    )
    assert res.status_code == 200
    case = res.json()["case"]
    case_id = case["case_id"]

    assert case["status"] == "HELD_FOR_REVIEW"
    assert case["evidence"]["ownership"]["status"] == "check_failed"
    assert case["evidence"]["screening"]["status"] == "no_match"
    assert "VF-INC-01" in [r["rule_id"] for r in case["policy"]["triggered_rules"]]

    # Cannot recommend while incomplete -> 409
    rec_fail = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={"actor_id": "analyst_maya", "action": "recommend_release", "reason": "Try before retry"},
    )
    assert rec_fail.status_code == 409

    # Retry verification recovers cleanly while preserving prior failure
    retried = client.post(
        f"/api/review/cases/{case_id}/retry-verification",
        headers=_headers(sid),
    )
    assert retried.status_code == 200
    r_case = retried.json()["case"]
    assert r_case["evidence"]["ownership"]["status"] == "completed"
    assert r_case["evidence"]["ownership"]["version"] == 2
    assert len(r_case["evidence"]["ownership_history"]) == 2
    assert r_case["evidence"]["ownership_history"][0]["status"] == "check_failed"
    assert r_case["evidence"]["ownership_history"][1]["status"] == "completed"

    actions = [e["action"] for e in r_case["timeline"]]
    assert "CHECK_FAILED_TIMEOUT" in actions
    assert "VERIFICATION_RETRIED_SUCCEEDED" in actions


def test_case_persists_across_reload_and_session_isolation() -> None:
    sid_a = f"session-a-{uuid.uuid4().hex[:8]}"
    sid_b = f"session-b-{uuid.uuid4().hex[:8]}"

    case_a = client.post("/api/review/cases", headers=_headers(sid_a), json={"scenario_id": "flagship_75k"}).json()["case"]
    case_b = client.post("/api/review/cases", headers=_headers(sid_b), json={"scenario_id": "flagship_75k"}).json()["case"]

    # Reload via GET survives refresh
    reloaded = client.get(f"/api/review/cases/{case_a['case_id']}", headers=_headers(sid_a))
    assert reloaded.status_code == 200
    assert reloaded.json()["case"]["case_id"] == case_a["case_id"]

    # Cross-session isolation -> 404
    cross = client.get(f"/api/review/cases/{case_a['case_id']}", headers=_headers(sid_b))
    assert cross.status_code == 404

    # Resetting session A leaves session B intact
    rst = client.post("/api/review/session/reset", headers=_headers(sid_a))
    assert rst.status_code == 200
    assert client.get(f"/api/review/cases/{case_a['case_id']}", headers=_headers(sid_a)).status_code == 404
    assert client.get(f"/api/review/cases/{case_b['case_id']}", headers=_headers(sid_b)).status_code == 200


def test_custom_threshold_case_via_api() -> None:
    sid = f"test-custom-{uuid.uuid4().hex[:8]}"
    res_low = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "custom", "amount_usd": 49_999, "intermediary_count": 3},
    )
    assert res_low.status_code == 200
    low_case = res_low.json()["case"]
    assert low_case["scenario_id"] == "custom"
    assert "49,999" in low_case["title"]
    assert low_case["policy"]["outcome"] == "CLEARED"
    assert low_case["status"] == "READY_FOR_DISPATCH"

    res_two_hops = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "custom", "amount_usd": 75_000, "intermediary_count": 2},
    )
    assert res_two_hops.status_code == 200
    two_hops_case = res_two_hops.json()["case"]
    assert two_hops_case["evidence"]["ownership"]["intermediary_count"] == 2
    assert two_hops_case["policy"]["outcome"] == "CLEARED"

    res_high = client.post(
        "/api/review/cases",
        headers=_headers(sid),
        json={"scenario_id": "custom", "amount_usd": 50_000, "intermediary_count": 3},
    )
    assert res_high.status_code == 200
    high_case = res_high.json()["case"]
    assert high_case["scenario_id"] == "custom"
    assert "50,000" in high_case["title"]
    assert high_case["policy"]["outcome"] == "HELD_FOR_REVIEW"
    assert high_case["status"] == "HELD_FOR_REVIEW"
