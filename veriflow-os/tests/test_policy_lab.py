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


def test_policy_b_rule_tuning_thresholds_and_bidirectional_changes():
    client = TestClient(app)
    sid, hdrs = _fresh_headers()
    try:
        base = client.get("/api/policy-lab/replay?capacity=100", headers=hdrs).json()

        # 1. Raise bank-change floor to $35k with always_hold_failed=True and raise large threshold to $135k
        tuned_res = client.get(
            "/api/policy-lab/replay",
            params={
                "capacity": 100,
                "bank_change_min_amount_usd": 35000,
                "always_hold_failed_verification": True,
                "large_payment_threshold_usd": 135000,
                "ownership_min_intermediaries": 3,
            },
            headers=hdrs,
        )
        assert tuned_res.status_code == 200
        tuned = tuned_res.json()
        assert tuned["policy_b_is_tuned"] is True
        assert tuned["replay_digest_sha256"] != base["replay_digest_sha256"]
        assert "-tuned-" in tuned["summary"]["policy_b"]["policy_version"]

        s = tuned["summary"]
        assert s["policy_b"]["held_count"] + s["policy_b"]["allowed_count"] == BATCH_SIZE
        assert s["decision_changes"]["allowed_to_held"] > 0
        assert s["decision_changes"]["held_to_allowed"] > 0
        assert s["decision_changes"]["total_changed"] == len(tuned["changed_payments"])
        assert s["decision_changes"]["net_review_delta"] == (
            s["policy_b"]["held_count"] - s["policy_a"]["held_count"]
        )

        # Case drill-down parity must match tuned replay results
        h2a_row = next(
            c for c in tuned["changed_payments"] if c["change_type"] == "held_to_allowed"
        )
        detail = client.get(
            f"/api/policy-lab/payments/{h2a_row['payment_id']}",
            params={
                "bank_change_min_amount_usd": 35000,
                "always_hold_failed_verification": True,
                "large_payment_threshold_usd": 135000,
                "ownership_min_intermediaries": 3,
            },
            headers=hdrs,
        )
        assert detail.status_code == 200
        d = detail.json()
        assert d["policy_a_result"]["decision"] == "HOLD"
        assert d["policy_b_result"]["decision"] == "ALLOW"

        # 2. Disabling always_hold_failed_verification lets low-value failed changes pass under the $35k floor
        relaxed_failed = client.get(
            "/api/policy-lab/replay",
            params={
                "capacity": 100,
                "bank_change_min_amount_usd": 35000,
                "always_hold_failed_verification": False,
                "large_payment_threshold_usd": 135000,
                "ownership_min_intermediaries": 3,
            },
            headers=hdrs,
        ).json()
        assert (
            relaxed_failed["summary"]["policy_b"]["held_count"]
            <= tuned["summary"]["policy_b"]["held_count"]
        )

        # 3. Tightening ownership depth to 2 intermediaries increases holds
        tight_own = client.get(
            "/api/policy-lab/replay",
            params={
                "capacity": 100,
                "bank_change_min_amount_usd": 0,
                "always_hold_failed_verification": True,
                "large_payment_threshold_usd": 100000,
                "ownership_min_intermediaries": 2,
            },
            headers=hdrs,
        ).json()
        assert tight_own["summary"]["policy_b"]["held_count"] > base["summary"]["policy_b"]["held_count"]

        # 4. Out-of-bounds parameter returns HTTP 400
        bad = client.get(
            "/api/policy-lab/replay",
            params={"ownership_min_intermediaries": 7},
            headers=hdrs,
        )
        assert bad.status_code == 400
    finally:
        client.post("/api/policy-lab/session/reset", headers=hdrs)


def test_tuned_policy_b_decision_activation_and_sample_enforcement():
    client = TestClient(app)
    sid, hdrs = _fresh_headers()
    tuned_cfg = {
        "bank_change_min_amount_usd": 50_000,
        "always_hold_failed_verification": True,
        "large_payment_threshold_usd": 120_000,
        "ownership_min_intermediaries": 3,
    }
    try:
        dec_res = client.post(
            "/api/policy-lab/decisions",
            json={
                "outcome": "approve_sandbox",
                "rationale": "Approve $50k bank-change floor while still holding failed verifications.",
                "reviewer_id": "approver_david",
                "review_capacity": 100,
                "policy_b_config": tuned_cfg,
            },
            headers=hdrs,
        )
        assert dec_res.status_code == 200
        dec = dec_res.json()["decision_history"][0]
        assert dec["policy_b_is_tuned"] is True
        assert dec["policy_b_config"]["bank_change_min_amount_usd"] == 50_000.0
        assert "-tuned-" in dec["policy_b_version"]

        # Saving does not activate yet
        state_before = client.get("/api/policy-lab/state", headers=hdrs).json()
        assert state_before["active_sandbox_policy"]["active_policy_id"] == POLICY_A_ID

        # Activate tuned decision
        act = client.post(
            "/api/policy-lab/activate",
            json={"decision_id": dec["decision_id"], "actor_id": "approver_david"},
            headers=hdrs,
        )
        assert act.status_code == 200
        active_pol = act.json()["active_sandbox_policy"]
        assert active_pol["active_policy_id"] == POLICY_B_ID
        assert active_pol["is_tuned"] is True
        assert active_pol["active_policy_version"] == dec["policy_b_version"]

        # Verify tuned rules on live sample payments:
        # $42.5k not_verified -> ALLOW (below $50k floor)
        ev_small_nv = client.post(
            "/api/policy-lab/evaluate-sample",
            json={"amount_usd": 42_500, "bank_change_verification_status": "not_verified"},
            headers=hdrs,
        ).json()
        assert ev_small_nv["evaluation"]["decision"] == "ALLOW"

        # $60k not_verified -> HOLD (meets $50k floor)
        ev_large_nv = client.post(
            "/api/policy-lab/evaluate-sample",
            json={"amount_usd": 60_000, "bank_change_verification_status": "not_verified"},
            headers=hdrs,
        ).json()
        assert ev_large_nv["evaluation"]["decision"] == "HOLD"
        assert [r["rule_id"] for r in ev_large_nv["evaluation"]["matched_rules"]] == ["VF-BNK-01"]

        # $20k verification_failed -> HOLD (always_hold_failed_verification=True)
        ev_small_fail = client.post(
            "/api/policy-lab/evaluate-sample",
            json={"amount_usd": 20_000, "bank_change_verification_status": "verification_failed"},
            headers=hdrs,
        ).json()
        assert ev_small_fail["evaluation"]["decision"] == "HOLD"

        # Revert restores Policy A Baseline so $60k not_verified is ALLOWED again
        rev = client.post(
            "/api/policy-lab/revert",
            json={"actor_id": "approver_david", "reason": "Reverting tuned policy"},
            headers=hdrs,
        )
        assert rev.status_code == 200
        assert rev.json()["active_sandbox_policy"]["active_policy_id"] == POLICY_A_ID

        ev_reverted = client.post(
            "/api/policy-lab/evaluate-sample",
            json={"amount_usd": 60_000, "bank_change_verification_status": "not_verified"},
            headers=hdrs,
        ).json()
        assert ev_reverted["evaluation"]["decision"] == "ALLOW"
    finally:
        client.post("/api/policy-lab/session/reset", headers=hdrs)


def test_policy_sensitivity_frontier_monotonicity_and_recommendation() -> None:
    client = TestClient(app)
    sens_res = client.get("/api/policy-lab/sensitivity?capacity=100")
    assert sens_res.status_code == 200
    sens = sens_res.json()

    replay_res = client.get("/api/policy-lab/replay?capacity=100")
    assert replay_res.status_code == 200
    assert replay_res.json()["sensitivity_frontier"] == sens

    points = sens["points"]
    assert len(points) == 9
    assert [p["label"] for p in points] == [
        "$0",
        "$5k",
        "$10k",
        "$15k",
        "$25k",
        "$35k",
        "$50k",
        "$75k",
        "$100k",
    ]

    # Monotonically non-increasing queue across floor increases
    held_counts = [p["policy_b_held_count"] for p in points]
    assert held_counts == sorted(held_counts, reverse=True)

    # Exact parity at $0 and $25,000 vs run_policy_comparison
    p0 = next(p for p in points if p["bank_change_min_amount_usd"] == 0.0)
    assert p0["policy_b_held_count"] == replay_res.json()["summary"]["policy_b"]["held_count"]
    assert p0["is_current_floor"] is True

    r25 = client.get("/api/policy-lab/replay?capacity=100&bank_change_min_amount_usd=25000").json()
    p25 = next(p for p in points if p["bank_change_min_amount_usd"] == 25_000.0)
    assert p25["policy_b_held_count"] == r25["summary"]["policy_b"]["held_count"]

    rec = sens["recommended_within_capacity"]
    assert rec is not None
    assert rec["within_capacity"] is True
    assert rec["policy_b_held_count"] <= 100
    feasible = [p for p in points if p["within_capacity"]]
    assert rec["scripted_high_risk_newly_held"] == max(
        p["scripted_high_risk_newly_held"] for p in feasible
    )

    # At capacity=50 (below baseline 74 holds), recommended_within_capacity is None
    tight = client.get("/api/policy-lab/sensitivity?capacity=50")
    assert tight.status_code == 200
    assert tight.json()["recommended_within_capacity"] is None

    # Out-of-range inputs return HTTP 400
    bad_cap = client.get("/api/policy-lab/sensitivity?capacity=0")
    assert bad_cap.status_code == 400
    bad_floor = client.get("/api/policy-lab/sensitivity?bank_change_min_amount_usd=999999")
    assert bad_floor.status_code == 400


def test_structured_verification_metadata_and_rule_attribution() -> None:
    client = TestClient(app)

    replay = client.get("/api/policy-lab/replay?capacity=100").json()
    summary = replay["summary"]
    attribution = summary["rule_attribution"]
    ops_effort = summary["ops_effort"]

    by_rule = {item["rule_id"]: item for item in attribution}
    assert "VF-BNK-01" in by_rule
    assert "VF-BASE-LARGE-01" in by_rule
    assert by_rule["VF-BNK-01"]["policy_a_holds"] == 0
    assert by_rule["VF-BNK-01"]["policy_b_holds"] > 0
    assert by_rule["VF-BNK-01"]["net_delta_holds"] == by_rule["VF-BNK-01"]["policy_b_holds"]
    assert ops_effort["policy_a_hours"] > 0
    assert ops_effort["policy_b_hours"] > ops_effort["policy_a_hours"]
    assert ops_effort["incremental_hours"] == round(
        ops_effort["policy_b_hours"] - ops_effort["policy_a_hours"], 1
    )
    assert ops_effort["workload_multiplier"] is not None

    # Failed check (PAY-0039) exposes record ID, method, failure code, and checked_at
    changed = replay["changed_payments"]
    failed_row = next(
        c for c in changed if c["bank_change_verification_status"] == "verification_failed"
    )
    failed_detail = client.get(f"/api/policy-lab/payments/{failed_row['payment_id']}").json()
    p_fail = failed_detail["payment"]
    assert p_fail["change_request_ref"].startswith("CR-2026-")
    assert p_fail["verification_record_id"].startswith("VER-2026-")
    assert p_fail["verification_method"] == "micro_deposit_and_callback"
    assert p_fail["verification_failure_code"] in {
        "account_name_mismatch",
        "contact_unreachable",
        "provider_timeout",
    }
    assert p_fail["verification_checked_at"] is not None

    # Not-verified check exposes change_request_ref + not_started method and null checked_at / record ID
    nv_row = next(c for c in changed if c["bank_change_verification_status"] == "not_verified")
    nv_detail = client.get(f"/api/policy-lab/payments/{nv_row['payment_id']}").json()
    p_nv = nv_detail["payment"]
    assert p_nv["change_request_ref"].startswith("CR-2026-")
    assert p_nv["verification_record_id"] is None
    assert p_nv["verification_method"] == "not_started"
    assert p_nv["verification_failure_code"] is None
    assert p_nv["verification_checked_at"] is None


def test_custom_csv_replay_and_marketplace_preset_in_memory_only() -> None:
    client = TestClient(app)
    sid = f"test-csv-{uuid.uuid4().hex[:8]}"

    # 1. Template (12 rows) and Marketplace Payouts (250 rows)
    tpl_res = client.get("/api/policy-lab/csv-template?preset=template")
    assert tpl_res.status_code == 200
    assert len(tpl_res.text.strip().splitlines()) == 13

    mkt_res = client.get("/api/policy-lab/csv-template?preset=marketplace_payouts")
    assert mkt_res.status_code == 200
    assert len(mkt_res.text.strip().splitlines()) == 251

    # 2. Replay 250-row Marketplace Payouts CSV in memory
    replay_res = client.post(
        "/api/policy-lab/replay-custom",
        headers={"X-VeriFlow-Session": sid},
        json={
            "csv_text": mkt_res.text,
            "batch_name": "veriflow_marketplace_payouts_250.csv",
            "review_capacity": 60,
        },
    )
    assert replay_res.status_code == 200
    data = replay_res.json()
    assert data["is_custom_batch"] is True
    assert data["summary"]["batch_size"] == 250
    assert len(data["sensitivity_frontier"]["points"]) == 9
    assert data["summary"]["rule_attribution"]
    assert set(c["payment_id"] for c in data["changed_payments"]) <= set(
        data["custom_case_details"].keys()
    )

    # 3. Verify uploaded CSV rows are not written to SQLite/DB store
    sentinel_csv = (
        "payment_id,supplier_name,amount_usd,destination_country,bank_details_changed,bank_change_verification_status\n"
        "CSV-UNQ-1,UNIQUE-INMEM-SENTINEL-CO,42000,US,true,not_verified\n"
    )
    custom_res = client.post(
        "/api/policy-lab/replay-custom",
        headers={"X-VeriFlow-Session": sid},
        json={"csv_text": sentinel_csv, "batch_name": "sentinel.csv", "review_capacity": 10},
    )
    assert custom_res.status_code == 200
    assert custom_res.json()["summary"]["decision_changes"]["allowed_to_held"] == 1
    from src.policy_lab import POLICY_LAB_DB_PATH
    if POLICY_LAB_DB_PATH.exists():
        assert "UNIQUE-INMEM-SENTINEL-CO" not in POLICY_LAB_DB_PATH.read_text(errors="ignore")

    # 4. Malformed CSV returns HTTP 400
    bad_res = client.post(
        "/api/policy-lab/replay-custom",
        headers={"X-VeriFlow-Session": sid},
        json={"csv_text": "payment_id,supplier_name\nX1,Bad Row\n"},
    )
    assert bad_res.status_code == 400
    assert "Missing required CSV column" in bad_res.json()["detail"]
