import pytest
import sys
import json
from pathlib import Path
from starlette.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.app import app
from entitynexus.backend.services.eccta_checker import evaluate_eccta_compliance
from entitynexus.backend.services.audit_vault import (
    canonical_hash,
    create_tamper_evident_snapshot,
    verify_snapshot,
    generate_audit_certificate_markdown
)
from entitynexus.backend.services.delta_monitor import (
    compute_state_deltas,
    toggle_monitoring,
    get_monitoring_status
)


# ============================================================================
# 1. ECCTA 2023 COMPLIANCE & RESTRICTIONS TESTS
# ============================================================================

def test_eccta_flags_corporate_director():
    """
    Test ECCTA Section 51:
    Detects corporate directors and classifies company as NON_COMPLIANT with high risk.
    """
    company_profile = {
        "company_id": "TEST-CORP-DIR",
        "company_name": "Test Offshore Front Ltd",
        "registered_address": "123 Commercial Way, London, UK",
        "officers": [
            {"name": "Nominee Services Panama SA", "role": "Corporate Director", "is_individual": False},
            {"name": "Jane Smith", "role": "Director", "is_individual": True}
        ]
    }
    psc_list = [
        {"name": "Jane Smith", "is_individual": True, "is_verified": True, "ownership_pct": 100.0}
    ]

    result = evaluate_eccta_compliance(company_profile, psc_list)
    assert result["has_corporate_director"] is True
    assert result["eccta_status"] == "NON_COMPLIANT"
    assert result["eccta_risk_score"] >= 40
    assert any(f["code"] == "ECCTA_S51_CORPORATE_DIRECTOR" for f in result["flags"])


def test_eccta_flags_mass_formation_po_box_address():
    """
    Test ECCTA registered office requirement:
    Flags mass-formation virtual address hubs like '71-75 Shelton Street' or 'PO Box'.
    """
    company_profile = {
        "company_id": "TEST-VIRTUAL-ADDR",
        "company_name": "Ghost Shell Ltd",
        "registered_address": "Suite 4B, 71-75 Shelton Street, Covent Garden, London, WC2H 9JQ",
        "officers": [
            {"name": "John Doe", "role": "Director", "is_individual": True}
        ]
    }
    psc_list = [
        {"name": "John Doe", "is_individual": True, "is_verified": True, "ownership_pct": 100.0}
    ]

    result = evaluate_eccta_compliance(company_profile, psc_list)
    assert result["address_flagged"] is True
    assert any(f["code"] == "ECCTA_INAPPROPRIATE_OFFICE_ADDRESS" for f in result["flags"])
    assert result["eccta_risk_score"] >= 25


def test_eccta_verified_psc_clean_profile():
    """
    Test compliant entity with natural directors and verified PSCs.
    """
    company_profile = {
        "company_id": "CLEAN-01",
        "company_name": "Clean Operations Ltd",
        "registered_address": "100 Bishopsgate, London, EC2N 4AG",
        "officers": [
            {"name": "Alice Cooper", "role": "Director", "is_individual": True}
        ]
    }
    psc_list = [
        {"name": "Alice Cooper", "is_individual": True, "is_verified": True, "ownership_pct": 100.0}
    ]

    result = evaluate_eccta_compliance(company_profile, psc_list)
    assert result["eccta_status"] == "VERIFIED"
    assert result["eccta_risk_score"] == 0
    assert result["verified_psc_count"] == 1
    assert result["unverified_psc_count"] == 0
    assert len(result["flags"]) == 0


# ============================================================================
# 2. CRYPTOGRAPHIC AUDIT VAULT & SHA-256 IMMUTABILITY TESTS
# ============================================================================

def test_canonical_hash_determinism():
    """
    Test that canonical_hash generates identical SHA-256 digests regardless of key order.
    """
    dict_a = {"z": 10, "a": "hello", "m": [1, 2, 3]}
    dict_b = {"a": "hello", "m": [1, 2, 3], "z": 10}

    hash_a = canonical_hash(dict_a)
    hash_b = canonical_hash(dict_b)

    assert hash_a == hash_b
    assert len(hash_a) == 64


def test_vault_snapshot_sealing_and_verification():
    """
    Test tamper-evident snapshot creation and verification.
    """
    case_id = "TEST-VAULT-999"
    test_data = {
        "company_id": "TEST-CO-999",
        "company_name": "Vault Test Corp",
        "registration_number": "99988877",
        "assessment": {
            "overall_score": 45,
            "verdict": "MEDIUM_RISK",
            "ubos": [{"name": "Test UBO", "ownership_pct": 50.0}]
        },
        "eccta": {"eccta_status": "VERIFIED"},
        "sanctions_summary": {"is_blocked_entity": False},
        "conflicts": {"conflict_status": "CLEAR"},
        "graph": {"nodes": [{"id": "1"}], "links": []}
    }

    # Seal snapshot
    receipt = create_tamper_evident_snapshot(case_id, test_data)
    assert receipt["status"] == "SEALED"
    assert len(receipt["sha256_hash"]) == 64

    # Verify authentic snapshot
    verification = verify_snapshot(case_id, receipt["sha256_hash"])
    assert verification["valid"] is True
    assert verification["tamper_evident"] is True
    assert verification["status"] == "VERIFIED_AUTHENTIC"

    # Verify with mismatched hash
    mismatched = verify_snapshot(case_id, "0000000000000000000000000000000000000000000000000000000000000000")
    assert mismatched["valid"] is False
    assert mismatched["status"] == "TAMPERED_OR_MISMATCH"


def test_audit_certificate_generation():
    """
    Test SRA/FCA audit certificate generation output.
    """
    case_id = "CASE-CERT-01"
    sample_hash = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    case_data = {
        "company_name": "Apex Holdings Ltd",
        "registration_number": "01234567",
        "assessment": {"overall_score": 20, "verdict": "LOW_RISK"},
        "eccta": {"status_badge": "🟢 ID VERIFIED"},
        "sanctions_summary": {"is_blocked_entity": False},
        "conflicts": {"conflict_status": "CLEAR"}
    }
    cert = generate_audit_certificate_markdown(case_id, case_data, sample_hash)
    assert "ENTITYNEXUS INSTITUTIONAL COMPLIANCE AUDIT CERTIFICATE" in cert
    assert "Apex Holdings Ltd" in cert
    assert sample_hash in cert
    assert "SRA Code of Conduct" in cert


# ============================================================================
# 3. CONTINUOUS DELTA WATCHDOG TESTS
# ============================================================================

def test_delta_detection_new_psc_and_threshold_crossing():
    """
    Test delta watchdog detects new PSCs, equity crossing the 25% threshold,
    and officer resignations.
    """
    baseline = {
        "pscs": [
            {"name": "Arthur Pendelton", "ownership_pct": 20.0},
            {"name": "Departing Partner", "ownership_pct": 30.0}
        ],
        "officers": [
            {"name": "Arthur Pendelton", "role": "Director"},
            {"name": "Retiring Director", "role": "Director"}
        ]
    }

    current = {
        "pscs": [
            # Arthur increased from 20% to 35% (crossed the statutory 25% boundary)
            {"name": "Arthur Pendelton", "ownership_pct": 35.0},
            # New PSC entered
            {"name": "New Strategic Investor", "ownership_pct": 45.0}
            # Departing Partner removed
        ],
        "officers": [
            {"name": "Arthur Pendelton", "role": "Director"},
            # Retiring Director removed
            # New Officer added
            {"name": "New Managing Director", "role": "Managing Director"}
        ]
    }

    deltas = compute_state_deltas(baseline, current)
    delta_types = [d["type"] for d in deltas]

    assert "PSC_EQUITY_THRESHOLD_CROSSED" in delta_types
    assert "NEW_PSC_APPOINTED" in delta_types
    assert "PSC_REMOVED" in delta_types
    assert "OFFICER_APPOINTED" in delta_types
    assert "OFFICER_RESIGNED" in delta_types

    # Ensure critical severity on statutory crossing
    statutory_shift = next(d for d in deltas if d["type"] == "PSC_EQUITY_THRESHOLD_CROSSED")
    assert statutory_shift["severity"] == "CRITICAL"
    assert "25%" in statutory_shift["detail"]


def test_delta_monitoring_toggle():
    """
    Test toggling watchdog monitoring register for an entity.
    """
    res1 = toggle_monitoring("TEST-MON-01", "Monitored Client Alpha")
    assert res1["status"] in ["ACTIVE", "ACTIVATED", "REGISTERED"]

    status1 = get_monitoring_status("TEST-MON-01")
    assert status1["is_monitored"] is True

    # Toggle off
    res2 = toggle_monitoring("TEST-MON-01", "Monitored Client Alpha")
    assert res2["status"] == "INACTIVE"

    status2 = get_monitoring_status("TEST-MON-01")
    assert status2["is_monitored"] is False


# ============================================================================
# 4. API INTEGRATION TESTS FOR NEW ENTERPRISE ENDPOINTS
# ============================================================================

def test_api_analyze_includes_eccta_and_vault_seal():
    """
    Verify /api/analyze returns ECCTA scorecard and sealed vault receipt.
    """
    client = TestClient(app)
    response = client.get("/api/analyze?company_id=VMG-909")
    assert response.status_code == 200
    data = response.json()

    # ECCTA check
    assert "eccta" in data
    assert "eccta_status" in data["eccta"]
    assert "eccta_risk_score" in data["eccta"]

    # Vault check
    assert "vault_receipt" in data
    assert "sha256_hash" in data["vault_receipt"]
    assert data["vault_receipt"]["status"] == "SEALED"


def test_api_vault_verify_endpoint():
    """
    Verify POST /api/vault/verify endpoint validates authentic snapshots.
    """
    client = TestClient(app)
    # First analyze to generate vault entry
    resp_init = client.get("/api/analyze?company_id=APX-001")
    assert resp_init.status_code == 200
    receipt = resp_init.json()["vault_receipt"]

    verify_payload = {
        "case_id": receipt["case_id"],
        "submitted_hash": receipt["sha256_hash"]
    }
    verify_resp = client.post("/api/vault/verify", json=verify_payload)
    assert verify_resp.status_code == 200
    verify_data = verify_resp.json()
    assert verify_data["valid"] is True
    assert verify_data["status"] == "VERIFIED_AUTHENTIC"


def test_api_monitor_toggle_endpoint():
    """
    Verify POST /api/monitor/toggle endpoint.
    """
    client = TestClient(app)
    payload = {
        "company_id": "API-TEST-99",
        "company_name": "API Test Firm Ltd",
        "baseline_state": {"pscs": [], "officers": []}
    }
    resp = client.post("/api/monitor/toggle", json=payload)
    assert resp.status_code == 200
    assert "status" in resp.json()

# ============================================================================
# 5. MULTI-USER CACHING & PERSISTENT CASE LEDGER TESTS
# ============================================================================

def test_registry_cache_layer():
    """Verify in-memory 24-hr TTL caching delivers near-instant response."""
    from entitynexus.backend.services.cache import registry_cache
    registry_cache.clear()

    company_no = "00095922"
    dummy_payload = {"company_id": "00095922", "company_name": "LLOYDS BANK PLC", "registration_number": "00095922"}

    # Initially empty
    assert registry_cache.get(company_no) is None

    # Set cache
    registry_cache.set(company_no, dummy_payload)
    cached = registry_cache.get(company_no)
    assert cached is not None
    assert cached["cached"] is True
    assert cached["company_name"] == "LLOYDS BANK PLC"

def test_cmra_high_transaction_value_escalates_to_edd():
    """Verify deal_value > £1,000,000 escalates a standard low-risk entity to EDD under Reg 28(12)/(13)."""
    from entitynexus.backend.services.cmra_generator import generate_cmra_document

    clean_entity = {
        "company_id": "CLEAN-01",
        "company_name": "Standard Trading Ltd",
        "assessment": {
            "overall_score": 15.0,
            "risk_tier": "LOW",
            "is_simplified_dd_eligible": False,
            "ubos": []
        }
    }

    # Low value transaction (£50,000)
    low_matter = {
        "matter_id": "MAT-001",
        "fee_earner_name": "John Doe",
        "practice_area": "Corporate",
        "deal_value_gbp": 50000.0,
        "funding_source": "UK Bank Wire",
        "origin_country": "United Kingdom"
    }
    cmra_low = generate_cmra_document(clean_entity, low_matter)
    assert cmra_low["cmra_status"] == "STANDARD_DUE_DILIGENCE"

    # High value transaction (£2,500,000) > £1,000,000 statutory threshold
    high_matter = {
        "matter_id": "MAT-002",
        "fee_earner_name": "John Doe",
        "practice_area": "Commercial Real Estate",
        "deal_value_gbp": 2500000.0,
        "funding_source": "UK Bank Wire",
        "origin_country": "United Kingdom"
    }
    cmra_high = generate_cmra_document(clean_entity, high_matter)
    assert cmra_high["cmra_status"] == "ENHANCED_DUE_DILIGENCE"
    assert "MANDATED" in cmra_high["cmra_verdict"]

def test_case_manager_sqlite_crud():
    """Verify SQLite persistent case ledger creates table, saves cases, and retrieves list."""
    from entitynexus.backend.services.case_manager import save_case, get_recent_cases
    import tempfile
    from pathlib import Path

    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_p = Path(tmp.name)
        saved = save_case(
            case_id="CASE-TEST-101",
            company_number="00095922",
            company_name="Lloyds Bank PLC",
            risk_score=20.0,
            verdict="APPROVE / SIMPLIFIED",
            cmra_status="SIMPLIFIED_DUE_DILIGENCE",
            analyst_name="Test Analyst",
            db_path=db_p
        )
        assert saved["status"] == "SAVED"

        recent = get_recent_cases(limit=10, db_path=db_p)
        assert len(recent) == 1
        assert recent[0]["case_id"] == "CASE-TEST-101"
        assert recent[0]["company_name"] == "Lloyds Bank PLC"
