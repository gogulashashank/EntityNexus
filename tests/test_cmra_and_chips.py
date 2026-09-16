import pytest
import sys
from pathlib import Path
from starlette.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.app import app
from entitynexus.backend.live_client import resolve_cached_snapshot
from entitynexus.backend.services.cmra_generator import generate_cmra_assessment

client = TestClient(app)

def test_rolls_royce_cached_snapshot_exists():
    snapshot = resolve_cached_snapshot("04706984")
    assert snapshot is not None
    assert "ROLLS-ROYCE" in snapshot["company_name"]
    assert snapshot["registration_number"] == "04706984"
    assert len(snapshot["entities"]) >= 3

def test_rolls_royce_by_name_resolution():
    snapshot = resolve_cached_snapshot("Rolls-Royce")
    assert snapshot is not None
    assert snapshot["registration_number"] == "04706984"

def test_cmra_generator_service():
    mock_analysis = {
        "company_id": "00095922",
        "company_name": "LLOYDS BANK PLC",
        "registration_number": "00095922",
        "jurisdiction": "United Kingdom",
        "business_sector": "Commercial Banking",
        "assessment": {
            "overall_score": 20.0,
            "risk_tier": "LOW",
            "is_simplified_dd_eligible": True,
            "max_structural_depth": 2,
            "corporate_entities_count": 2,
            "ubos": [],
            "red_flags": []
        },
        "eccta": {
            "eccta_status": "VERIFIED",
            "verified_psc_count": 2,
            "unverified_psc_count": 0,
            "has_corporate_director": False
        }
    }

    # Standard real estate acquisition
    cmra = generate_cmra_assessment(
        analysis_data=mock_analysis,
        matter_type="Commercial Real Estate Acquisition",
        deal_value_gbp=5000000.0,
        is_cash_funded=False
    )
    assert cmra["company_name"] == "LLOYDS BANK PLC"
    assert "SIMPLIFIED" in cmra["cdd_badge"]
    assert len(cmra["mitigation_steps"]) >= 2
    assert "# SRA STATUTORY CLIENT AND MATTER RISK ASSESSMENT" in cmra["markdown_note"]

def test_cmra_high_risk_triggers_edd():
    mock_high_risk = {
        "company_id": "VMG-909",
        "company_name": "Vanguard Maritime Group Ltd",
        "registration_number": "08914522",
        "jurisdiction": "United Kingdom",
        "assessment": {
            "overall_score": 85.0,
            "risk_tier": "HIGH / PROHIBITIVE",
            "ubos": [{"name": "Viktor Kazakov", "pep_status": True, "effective_ownership_pct": 85.0}],
            "red_flags": [{"category": "PEP", "description": "Foreign PEP"}]
        },
        "eccta": {"eccta_status": "NON_COMPLIANT", "unverified_psc_count": 1, "has_corporate_director": True}
    }

    cmra = generate_cmra_assessment(
        analysis_data=mock_high_risk,
        matter_type="Cross-Border M&A",
        deal_value_gbp=25000000.0,
        is_cash_funded=True
    )
    assert cmra["overall_cdd_level"] == "ENHANCED_DUE_DILIGENCE"
    assert "MANDATED" in cmra["cdd_badge"]
    assert len(cmra["edd_triggers"]) >= 2
    assert any("Regulation 33" in s for s in cmra["statutory_citations"])

def test_api_generate_cmra_endpoint():
    res = client.post("/api/generate-cmra", json={
        "analysis_data": {
            "company_id": "00095922",
            "company_name": "LLOYDS BANK PLC",
            "assessment": {"overall_score": 20.0, "ubos": []}
        },
        "matter_type": "Commercial Real Estate",
        "deal_value_gbp": 10000000.0,
        "is_cash_funded": False
    })
    assert res.status_code == 200
    data = res.json()
    assert "markdown_note" in data
    assert data["matter_type"] == "Commercial Real Estate"
