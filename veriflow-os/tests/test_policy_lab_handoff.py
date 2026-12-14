import uuid

from fastapi.testclient import TestClient

from api import app

client = TestClient(app)


def _headers(session_id: str) -> dict[str, str]:
    return {"X-VeriFlow-Session": session_id}


def _find_payment_by_verification_status(status: str, min_amount: float = 26_000.0) -> str:
    res = client.get("/api/policy-lab/replay?capacity=100")
    assert res.status_code == 200
    for row in res.json()["changed_payments"]:
        if (
            row["bank_change_verification_status"] == status
            and float(row["amount_usd"]) >= min_amount
        ):
            return row["payment_id"]
    raise AssertionError(f"Could not find changed payment with status={status}")


def test_escalate_not_verified_and_failed_payments_default_and_tuned() -> None:
    sid = f"test-handoff-esc-{uuid.uuid4().hex[:8]}"
    pid_not_verified = _find_payment_by_verification_status("not_verified")
    pid_failed = _find_payment_by_verification_status("verification_failed")

    res_nv = client.post(
        "/api/review/cases/from-policy-lab",
        headers=_headers(sid),
        json={"payment_id": pid_not_verified},
    )
    assert res_nv.status_code == 200
    c_nv = res_nv.json()["case"]
    assert c_nv["status"] == "HELD_FOR_REVIEW"
    assert c_nv["funds_dispatched"] is False
    assert c_nv["source_context"]["origin"] == "policy_lab"
    assert c_nv["source_context"]["payment_id"] == pid_not_verified
    assert c_nv["evidence"]["bank_verification"]["status"] == "not_verified"
    assert [r["rule_id"] for r in c_nv["policy"]["triggered_rules"]] == ["VF-BNK-01"]
    assert c_nv["policy"]["policy_version"] == "VF-POL-B-2026.12-v1"

    tuned_cfg = {
        "bank_change_min_amount_usd": 25_000.0,
        "always_hold_failed_verification": True,
        "large_payment_threshold_usd": 125_000.0,
        "ownership_min_intermediaries": 3,
    }
    res_f = client.post(
        "/api/review/cases/from-policy-lab",
        headers=_headers(sid),
        json={"payment_id": pid_failed, "policy_b_config": tuned_cfg},
    )
    assert res_f.status_code == 200
    c_f = res_f.json()["case"]
    assert c_f["status"] == "HELD_FOR_REVIEW"
    assert c_f["funds_dispatched"] is False
    assert c_f["evidence"]["bank_verification"]["status"] == "verification_failed"
    assert "VF-BNK-01" in [r["rule_id"] for r in c_f["policy"]["triggered_rules"]]
    assert "-tuned-" in c_f["policy"]["policy_version"]


def test_complete_bank_verification_then_dual_control_and_idempotent_dispatch() -> None:
    sid = f"test-handoff-verify-{uuid.uuid4().hex[:8]}"
    pid = _find_payment_by_verification_status("not_verified")

    case_id = client.post(
        "/api/review/cases/from-policy-lab",
        headers=_headers(sid),
        json={"payment_id": pid},
    ).json()["case"]["case_id"]

    # Empty note rejected
    bad_verify = client.post(
        f"/api/review/cases/{case_id}/verify-bank-change",
        headers=_headers(sid),
        json={"actor_id": "analyst_maya", "note": "   "},
    )
    assert bad_verify.status_code == 400

    # Complete out-of-band callback -> v2 verified, v1 preserved
    v_res = client.post(
        f"/api/review/cases/{case_id}/verify-bank-change",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "note": "Called registered treasury CFO line and verified updated IBAN.",
        },
    )
    assert v_res.status_code == 200
    v_case = v_res.json()["case"]
    bv = v_case["evidence"]["bank_verification"]
    assert bv["version"] == 2
    assert bv["status"] == "verified"
    assert len(v_case["evidence"]["bank_verification_history"]) == 2
    assert v_case["evidence"]["bank_verification_history"][0]["status"] == "not_verified"
    assert any(ev["action"] == "BANK_VERIFICATION_COMPLETED" for ev in v_case["timeline"])
    assert v_case["status"] == "HELD_FOR_REVIEW"
    assert v_case["funds_dispatched"] is False

    # Dual control: analyst recommends, same analyst blocked from approving
    rec = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "action": "recommend_release",
            "reason": "Out-of-band callback verified v2 bank details.",
        },
    )
    assert rec.status_code == 200
    assert rec.json()["case"]["status"] == "PENDING_APPROVAL"

    self_app = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "action": "approve_release",
            "reason": "Self-approval attempt",
        },
    )
    assert self_app.status_code == 403

    # Separate approver approves -> snapshot binds bank_verification_version == 2
    app_res = client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "approver_david",
            "action": "approve_release",
            "reason": "Callback confirmation and invoice match approved.",
        },
    )
    assert app_res.status_code == 200
    approved = app_res.json()["case"]
    assert approved["status"] == "APPROVED_FOR_DISPATCH"
    assert approved["active_approval"]["bound_snapshot"]["bank_verification_version"] == 2
    assert approved["active_approval"]["bound_snapshot"]["bank_verification_status"] == "verified"

    # Simulated dispatch succeeds once and replays idempotently
    d1 = client.post(
        f"/api/review/cases/{case_id}/dispatch",
        headers=_headers(sid),
        json={"actor_id": "approver_david"},
    )
    d2 = client.post(
        f"/api/review/cases/{case_id}/dispatch",
        headers=_headers(sid),
        json={"actor_id": "approver_david"},
    )
    assert d1.status_code == 200 and d2.status_code == 200
    assert d1.json()["case"]["funds_dispatched"] is True
    assert (
        d1.json()["case"]["dispatch_record"]["dispatch_id"]
        == d2.json()["case"]["dispatch_record"]["dispatch_id"]
    )


def test_post_approval_destination_account_change_resets_bank_verification() -> None:
    sid = f"test-handoff-edit-{uuid.uuid4().hex[:8]}"
    pid = _find_payment_by_verification_status("not_verified")

    case_id = client.post(
        "/api/review/cases/from-policy-lab",
        headers=_headers(sid),
        json={"payment_id": pid},
    ).json()["case"]["case_id"]

    client.post(
        f"/api/review/cases/{case_id}/verify-bank-change",
        headers=_headers(sid),
        json={"actor_id": "analyst_maya", "note": "Initial callback verified."},
    )
    client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "analyst_maya",
            "action": "recommend_release",
            "reason": "Verified bank account v2.",
        },
    )
    client.post(
        f"/api/review/cases/{case_id}/actions",
        headers=_headers(sid),
        json={
            "actor_id": "approver_david",
            "action": "approve_release",
            "reason": "Approved for release.",
        },
    )

    # Material edit to destination_account post-approval
    edited = client.post(
        f"/api/review/cases/{case_id}/update-payment",
        headers=_headers(sid),
        json={
            "destination_account": "SYN-GB-9999-NEW-ACCT",
            "reason": "Supplier submitted another destination account edit.",
        },
    )
    assert edited.status_code == 200
    ed_case = edited.json()["case"]
    assert ed_case["status"] == "HELD_FOR_REVIEW"
    assert ed_case["requires_fresh_approval"] is True
    assert ed_case["active_approval"] is None
    assert ed_case["evidence"]["bank_verification"]["version"] == 3
    assert ed_case["evidence"]["bank_verification"]["status"] == "not_verified"
    assert "VF-BNK-01" in [r["rule_id"] for r in ed_case["policy"]["triggered_rules"]]

    # Dispatch is now blocked with 409
    blocked_dsp = client.post(
        f"/api/review/cases/{case_id}/dispatch",
        headers=_headers(sid),
        json={"actor_id": "approver_david"},
    )
    assert blocked_dsp.status_code == 409


def test_session_case_queue_and_isolation() -> None:
    sid_a = f"test-queue-a-{uuid.uuid4().hex[:8]}"
    sid_b = f"test-queue-b-{uuid.uuid4().hex[:8]}"
    pid = _find_payment_by_verification_status("not_verified")

    c1 = client.post(
        "/api/review/cases",
        headers=_headers(sid_a),
        json={"scenario_id": "flagship_75k"},
    )
    c2 = client.post(
        "/api/review/cases/from-policy-lab",
        headers=_headers(sid_a),
        json={"payment_id": pid},
    )
    assert c1.status_code == 200 and c2.status_code == 200

    list_a = client.get("/api/review/cases", headers=_headers(sid_a)).json()["cases"]
    list_b = client.get("/api/review/cases", headers=_headers(sid_b)).json()["cases"]
    assert len(list_a) == 2
    assert len(list_b) == 0

    reset_res = client.post("/api/review/session/reset", headers=_headers(sid_a))
    assert reset_res.status_code == 200
    assert reset_res.json()["deleted_cases"] == 2
    assert client.get("/api/review/cases", headers=_headers(sid_a)).json()["cases"] == []
