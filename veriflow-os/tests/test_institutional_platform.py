from fastapi.testclient import TestClient

from api import app
from src.live_registry import ISO20022_SAMPLES, parse_iso20022_pacs008

client = TestClient(app)


def test_policy_preview_and_dynamic_evaluate_override():
    base_res = client.post("/api/policy/preview", json={"overrides": None})
    tight_res = client.post(
        "/api/policy/preview",
        json={"overrides": {"base_transfer_limit_usd": 50000, "ubo_threshold_pct": 0.10}},
    )
    assert base_res.status_code == 200
    assert tight_res.status_code == 200
    assert base_res.json()["policy_version_hash"] != tight_res.json()["policy_version_hash"]

    # Lowering cap to $20k should escalate a clean $45k transfer
    eval_res = client.post(
        "/api/evaluate",
        json={
            "intent": {
                "intent_id": "POL-TEST-01",
                "agent_id": "ap-bot",
                "sender_id": "ENT_001",
                "receiver_id": "ENT_000",
                "amount_usd": 45000,
                "currency": "USD",
                "stated_reason": "Routine invoice",
            },
            "simulate_shock": False,
            "policy_overrides": {"base_transfer_limit_usd": 20000},
        },
    )
    assert eval_res.status_code == 200
    dec = eval_res.json()["decision"]
    assert dec["decision"] == "ESCALATE"
    assert "EXCEEDS_DYNAMIC_MACRO_CAP" in dec["triggered_rules"]
    assert dec["cited_evidence"]["policy_version_hash"] == (
        client.post("/api/policy/preview", json={"overrides": {"base_transfer_limit_usd": 20000}})
        .json()["policy_version_hash"]
    )


def test_live_registry_screen_and_iso20022_endpoints():
    # Safe UK entity
    hsbc = client.post(
        "/api/registry/screen",
        json={"query": "HSBC BANK PLC", "amount_usd": 45000},
    )
    assert hsbc.status_code == 200
    hsbc_body = hsbc.json()
    assert hsbc_body["decision"]["decision"] == "APPROVE"
    assert len(hsbc_body["decision"]["topology_hash"]) > 0

    # OFAC 50% Rule parent contagion (Gazprom Austria -> PJSC Gazprom)
    gaz = client.post(
        "/api/registry/screen",
        json={"query": "Gazprom Austria GmbH", "amount_usd": 120000},
    )
    assert gaz.status_code == 200
    gaz_body = gaz.json()
    assert gaz_body["decision"]["decision"] == "BLOCK"
    assert "OFAC_50PCT_PARENT_CONTAGION" in gaz_body["decision"]["triggered_rules"]
    assert len(gaz_body["sanctions_matches"]) >= 1

    # ISO 20022 samples & evaluation
    samples_res = client.get("/api/iso20022/samples")
    assert samples_res.status_code == 200
    samples = samples_res.json()["samples"]
    assert "offshore_shell_sepa" in samples

    parsed = parse_iso20022_pacs008(ISO20022_SAMPLES["offshore_shell_sepa"]["xml"])
    assert parsed["creditor_name"] == "MERIDIAN OFFSHORE HOLDINGS LTD"
    assert parsed["amount"] == 92000.0

    iso_res = client.post(
        "/api/iso20022/evaluate",
        json={"xml_payload": samples["offshore_shell_sepa"]["xml"]},
    )
    assert iso_res.status_code == 200
    iso_body = iso_res.json()
    assert iso_body["parsed_wire"]["creditor_country"] == "KY"
    assert iso_body["decision"]["decision"] == "BLOCK"
    assert "HIDDEN_UBO_25PCT" in iso_body["decision"]["triggered_rules"]

    bad_iso = client.post("/api/iso20022/evaluate", json={"xml_payload": "<broken>"})
    assert bad_iso.status_code == 400


def test_consortium_zero_pii_cross_bank_relay():
    sc_res = client.get("/api/consortium/scenarios")
    assert sc_res.status_code == 200
    assert len(sc_res.json()["scenarios"]) == 3

    on_res = client.post(
        "/api/consortium/simulate",
        json={"scenario_id": "shell_layering_ring", "relay_enabled": True},
    ).json()
    assert on_res["exact_hash_match"] is True
    assert on_res["bank_a"]["wl_hash"] == on_res["bank_b"]["wl_hash"]
    assert on_res["relay_packet"]["pii_fields_transmitted"] == 0
    assert on_res["bank_b"]["verdict"] == "BLOCK"

    off_res = client.post(
        "/api/consortium/simulate",
        json={"scenario_id": "shell_layering_ring", "relay_enabled": False},
    ).json()
    assert off_res["bank_b"]["verdict"] == "APPROVE"


def test_shadow_mode_replay_and_sar_dossier():
    shadow = client.post("/api/shadow-replay", json={"batch_size": 500})
    assert shadow.status_code == 200
    body = shadow.json()
    comp = body["comparison"]
    assert comp["total_wires"] == 500
    assert comp["false_positive_reduction_pct"] > 70.0
    assert comp["veriflow_illicit_caught"] == comp["illicit_wires"]
    assert len(body["case_queue"]) >= 6

    first_case = body["case_queue"][0]
    sar_res = client.post(
        "/api/workbench/sar",
        json={
            "case_payload": first_case,
            "analyst_action": "FILE_SAR",
            "analyst_note": "Confirmed 3-hop offshore shell structure.",
        },
    )
    assert sar_res.status_code == 200
    sar = sar_res.json()
    assert sar["schema"] == "veriflow.fincrime.sar_dossier.v1"
    assert sar["operator_decision"] == "FILE_SAR"
    assert len(sar["chained_operator_receipt_hash"]) == 64


def test_shadow_replay_malformed_csv_values_and_direct_screening():
    dirty_shadow = client.post(
        "/api/shadow-replay",
        json={
            "batch_size": 10,
            "custom_rows": [
                {
                    "amount_usd": None,
                    "hidden_ubo_pct": "42%",
                    "country": "KY",
                    "reason": "Dirty null amount with percent UBO",
                },
                {
                    "amount_usd": "$45,000",
                    "hidden_ubo_pct": "",
                    "country": "US",
                    "reason": "Clean formatted dollar amount",
                },
            ],
        },
    )
    assert dirty_shadow.status_code == 200
    comp = dirty_shadow.json()["comparison"]
    assert comp["total_wires"] == 2
    assert comp["illicit_wires"] == 1
    assert comp["veriflow_illicit_caught"] == 1

    unknown_screen = client.post(
        "/api/registry/screen",
        json={"query": "Nonexistent Fake Corp XYZ 999", "amount_usd": 50000},
    )
    assert unknown_screen.status_code == 200
    assert unknown_screen.json()["source_mode"] == "direct_screening"
