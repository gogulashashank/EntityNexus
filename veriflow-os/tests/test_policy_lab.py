import copy
import uuid

from fastapi.testclient import TestClient

from api import app
from src.policy_lab import (
    BATCH_SIZE,
    POLICY_A_ID,
    POLICY_B_ID,
    evaluate_payment,
    generate_supplier_payment_batch,
    get_payment_case_comparison,
    reset_policy_lab_session,
    run_policy_comparison,
)


def _fresh_headers() -> tuple[str, dict[str, str]]:
    sid = f"test-pl-{uuid.uuid4().hex[:10]}"
    return sid, {"X-VeriFlow-Session": sid}


def test_deterministic_replay_and_seed_repeatability():
    sid1, _ = _fresh_headers()
    sid2, _ = _fresh_headers()
    try:
        r1 = run_policy_comparison(sid1, review_capacity=100)
        r2 = run_policy_comparison(sid2, review_capacity=100)

        assert r1["summary"]["batch_size"] == BATCH_SIZE
        assert r1["replay_digest_sha256"] == r2["replay_digest_sha256"]
        assert r1["summary"]["policy_a"] == r2["summary"]["policy_a"]
        assert r1["summary"]["policy_b"] == r2["summary"]["policy_b"]
        assert [c["payment_id"] for c in r1["changed_payments"]] == [
            c["payment_id"] for c in r2["changed_payments"]
        ]
    finally:
        reset_policy_lab_session(sid1)
        reset_policy_lab_session(sid2)


def test_bank_change_verification_states_and_baseline_preservation():
    batch = generate_supplier_payment_batch()

    # Find examples directly from the fixture
    legit_not_verified = next(
        r["payment_input"]
        for r in batch
        if r["eval_label"]["scenario_tag"] == "legitimate_change_not_verified"
    )
    legit_failed = next(
        r["payment_input"]
        for r in batch
        if r["eval_label"]["scenario_tag"] == "legitimate_change_verification_failed"
    )
    verified_small = next(
        r["payment_input"]
        for r in batch
        if r["eval_label"]["scenario_tag"] == "verified_bank_change"
    )
    verified_large = next(
        r["payment_input"]
        for r in batch
        if r["eval_label"]["scenario_tag"] == "verified_bank_change_large"
    )

    # 1. Unverified & failed bank changes: ALLOW under A, HOLD (VF-BNK-01) under B with distinct explanations
    eval_nv_a = evaluate_payment(legit_not_verified, POLICY_A_ID)
    eval_nv_b = evaluate_payment(legit_not_verified, POLICY_B_ID)
    assert eval_nv_a["decision"] == "ALLOW"
    assert eval_nv_b["decision"] == "HOLD"
    assert [r["rule_id"] for r in eval_nv_b["matched_rules"]] == ["VF-BNK-01"]
    assert any(ev.get("state") == "not_verified" for ev in eval_nv_b["evidence_used"])

    eval_fail_a = evaluate_payment(legit_failed, POLICY_A_ID)
    eval_fail_b = evaluate_payment(legit_failed, POLICY_B_ID)
    assert eval_fail_a["decision"] == "ALLOW"
    assert eval_fail_b["decision"] == "HOLD"
    assert [r["rule_id"] for r in eval_fail_b["matched_rules"]] == ["VF-BNK-01"]
    assert any(ev.get("state") == "verification_failed" for ev in eval_fail_b["evidence_used"])
    assert eval_nv_b["reason"] != eval_fail_b["reason"]
    assert eval_nv_b["next_action"] != eval_fail_b["next_action"]

    # 2. Independently verified bank change (< $100k): passes both Policy A and Policy B
    eval_vs_a = evaluate_payment(verified_small, POLICY_A_ID)
    eval_vs_b = evaluate_payment(verified_small, POLICY_B_ID)
    assert eval_vs_a["decision"] == "ALLOW"
    assert eval_vs_b["decision"] == "ALLOW"
    assert eval_vs_b["matched_rules"] == []

    # 3. Independently verified bank change (>= $100k): does NOT trigger VF-BNK-01, still held by baseline
    eval_vl_b = evaluate_payment(verified_large, POLICY_B_ID)
    assert eval_vl_b["decision"] == "HOLD"
    assert [r["rule_id"] for r in eval_vl_b["matched_rules"]] == ["VF-BASE-LARGE-01"]


def test_eval_label_mutations_cannot_change_payment_decisions():
    batch = generate_supplier_payment_batch()
    sample = copy.deepcopy(batch[0])

    dec_a_1 = evaluate_payment(sample["payment_input"], POLICY_A_ID)
    dec_b_1 = evaluate_payment(sample["payment_input"], POLICY_B_ID)

    # Corrupt synthetic eval_label wildly; payment_input stays untouched
    sample["eval_label"] = {
        "risk_class": "scripted_high_risk",
        "scenario_tag": "scripted_bec_verification_failed",
        "notes": "Tampered synthetic evaluation label",
    }

    dec_a_2 = evaluate_payment(sample["payment_input"], POLICY_A_ID)
    dec_b_2 = evaluate_payment(sample["payment_input"], POLICY_B_ID)

    assert dec_a_1 == dec_a_2
    assert dec_b_1 == dec_b_2


def test_batch_reconciliation_and_case_drilldown_parity():
    client = TestClient(app)
    sid, hdrs = _fresh_headers()
    try:
        res = client.get("/api/policy-lab/replay?capacity=100", headers=hdrs)
        assert res.status_code == 200
        body = res.json()
        s = body["summary"]
        changed = body["changed_payments"]

        # Total invariants
        assert s["batch_size"] == 1000
        assert s["policy_a"]["held_count"] + s["policy_a"]["allowed_count"] == 1000
        assert s["policy_b"]["held_count"] + s["policy_b"]["allowed_count"] == 1000

        dc = s["decision_changes"]
        assert dc["allowed_to_held"] + dc["held_to_allowed"] == dc["total_changed"]
        assert len(changed) == dc["total_changed"]
        assert (
            len([c for c in changed if c["change_type"] == "allowed_to_held"])
            == dc["allowed_to_held"]
        )
        assert (
            len([c for c in changed if c["change_type"] == "held_to_allowed"])
            == dc["held_to_allowed"]
        )
        assert dc["net_review_delta"] == (
            s["policy_b"]["held_count"] - s["policy_a"]["held_count"]
        )

        # Scripted high-risk reconciliation
        hr = s["scripted_high_risk"]
        assert (
            hr["already_held_baseline"]
            + hr["newly_held_by_policy_b"]
            + hr["still_allowed_both"]
            == hr["total"]
        )
        assert (
            len([c for c in changed if c["risk_class"] == "scripted_high_risk"])
            == hr["newly_held_by_policy_b"]
        )

        # Legitimate newly-held reconciliation
        leg = s["legitimate_newly_held"]
        assert leg["not_verified"] + leg["verification_failed"] == leg["total"]
        assert (
            len([c for c in changed if c["risk_class"] != "scripted_high_risk"])
            == leg["total"]
        )

        # Case-level drill-down parity for changed payments
        for sample_row in (changed[0], changed[-1]):
            pid = sample_row["payment_id"]
            detail = client.get(f"/api/policy-lab/payments/{pid}", headers=hdrs)
            assert detail.status_code == 200
            d = detail.json()
            assert d["policy_a_result"]["decision"] == sample_row["policy_a_decision"]
            assert d["policy_b_result"]["decision"] == sample_row["policy_b_decision"]
            assert [r["rule_id"] for r in d["policy_b_result"]["matched_rules"]] == sample_row[
                "policy_b_rules"
            ]
            assert d == get_payment_case_comparison(pid)
    finally:
        client.post("/api/policy-lab/session/reset", headers=hdrs)


def test_capacity_delta_calculations_across_values():
    client = TestClient(app)
    sid, hdrs = _fresh_headers()
    try:
        r_80 = client.get("/api/policy-lab/replay?capacity=80", headers=hdrs).json()["summary"]
        r_100 = client.get("/api/policy-lab/replay?capacity=100", headers=hdrs).json()["summary"]
        r_150 = client.get("/api/policy-lab/replay?capacity=150", headers=hdrs).json()["summary"]

        b_held = r_100["policy_b"]["held_count"]
        assert b_held == 116
        assert r_80["workload"]["policy_b"]["delta"] == b_held - 80
        assert r_80["workload"]["policy_b"]["status_label"] == "36 over capacity"
        assert r_100["workload"]["policy_b"]["status_label"] == "16 over capacity"
        assert r_150["workload"]["policy_b"]["delta"] == b_held - 150
        assert r_150["workload"]["policy_b"]["status_label"] == "34 under capacity"
    finally:
        client.post("/api/policy-lab/session/reset", headers=hdrs)


def test_saved_decision_persistence_sandbox_activation_and_revert():
    client = TestClient(app)
    sid, hdrs = _fresh_headers()
    try:
        # 1. Default active sandbox policy is Policy A -> sample unverified bank change is ALLOWED
        ev1 = client.post("/api/policy-lab/evaluate-sample", headers=hdrs).json()
        assert ev1["active_sandbox_policy"]["active_policy_id"] == POLICY_A_ID
        assert ev1["evaluation"]["decision"] == "ALLOW"

        # 2. Saving a non-empty rationale is required
        bad_save = client.post(
            "/api/policy-lab/decisions",
            json={"outcome": "approve_sandbox", "rationale": "   ", "reviewer_id": "approver_david"},
            headers=hdrs,
        )
        assert bad_save.status_code == 400

        # 3. Record 'keep_baseline' first — cannot be used to activate Policy B
        keep_res = client.post(
            "/api/policy-lab/decisions",
            json={
                "outcome": "keep_baseline",
                "rationale": "Initial check before confirming review capacity",
                "reviewer_id": "analyst_maya",
                "review_capacity": 100,
            },
            headers=hdrs,
        )
        assert keep_res.status_code == 200
        keep_id = keep_res.json()["decision_history"][0]["decision_id"]
        bad_act = client.post(
            "/api/policy-lab/activate",
            json={"decision_id": keep_id, "actor_id": "approver_david"},
            headers=hdrs,
        )
        assert bad_act.status_code == 409

        # 4. Record 'approve_sandbox' — saving alone must NOT activate Policy B yet
        app_res = client.post(
            "/api/policy-lab/decisions",
            json={
                "outcome": "approve_sandbox",
                "rationale": "Capacity increased to 130 reviews; approve bank-change hold for sandbox.",
                "reviewer_id": "approver_david",
                "review_capacity": 130,
            },
            headers=hdrs,
        )
        assert app_res.status_code == 200
        app_state = app_res.json()
        assert app_state["active_sandbox_policy"]["active_policy_id"] == POLICY_A_ID
        assert len(app_state["decision_history"]) == 2
        app_id = app_state["decision_history"][0]["decision_id"]

        # 5. Explicitly activate Policy B in sandbox -> sample evaluation now returns HOLD (VF-BNK-01)
        act_res = client.post(
            "/api/policy-lab/activate",
            json={"decision_id": app_id, "actor_id": "approver_david"},
            headers=hdrs,
        )
        assert act_res.status_code == 200
        assert act_res.json()["active_sandbox_policy"]["active_policy_id"] == POLICY_B_ID
        assert act_res.json()["active_sandbox_policy"]["can_revert"] is True

        # Persisted across fresh state read (simulating page reload)
        reloaded = client.get("/api/policy-lab/state", headers=hdrs).json()
        assert reloaded["active_sandbox_policy"]["active_policy_id"] == POLICY_B_ID
        assert len(reloaded["decision_history"]) == 2

        ev2 = client.post("/api/policy-lab/evaluate-sample", headers=hdrs).json()
        assert ev2["active_sandbox_policy"]["active_policy_id"] == POLICY_B_ID
        assert ev2["evaluation"]["decision"] == "HOLD"
        assert [r["rule_id"] for r in ev2["evaluation"]["matched_rules"]] == ["VF-BNK-01"]

        # 6. Revert restores Policy A Baseline and ALLOW decision on sample
        rev_res = client.post(
            "/api/policy-lab/revert",
            json={"actor_id": "approver_david", "reason": "Reverting after sandbox verification"},
            headers=hdrs,
        )
        assert rev_res.status_code == 200
        assert rev_res.json()["active_sandbox_policy"]["active_policy_id"] == POLICY_A_ID

        ev3 = client.post("/api/policy-lab/evaluate-sample", headers=hdrs).json()
        assert ev3["evaluation"]["decision"] == "ALLOW"

        # 7. Existing $75,000 review workbench remains untouched and operational
        flagship = client.post(
            "/api/review/cases", json={"scenario_id": "flagship_75k"}, headers=hdrs
        )
        assert flagship.status_code == 200
        assert flagship.json()["case"]["status"] == "HELD_FOR_REVIEW"
    finally:
        client.post("/api/policy-lab/session/reset", headers=hdrs)
        client.post("/api/review/session/reset", headers=hdrs)
