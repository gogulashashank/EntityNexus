import pytest
import sys
from pathlib import Path
from starlette.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.app import app
from entitynexus.backend.services.gleif_service import gleif_adapter
from entitynexus.backend.engine import OwnershipGraphEngine

client = TestClient(app)

@pytest.mark.anyio
async def test_gleif_adapter_resolves_lei():
    """Verify GLEIF Level 2 ownership adapter resolves direct and ultimate parents."""
    res = await gleif_adapter.resolve_global_entity("549300PPXHEU2JF0AM85")
    assert res["lei"] == "549300PPXHEU2JF0AM85"
    assert "LLOYDS" in res["legal_name"].upper()
    assert "level2_ownership" in res
    assert res["level2_ownership"]["ultimate_parent"] is not None
    assert "Lloyds Banking Group" in res["level2_ownership"]["ultimate_parent"]["parent_name"]

def test_api_gleif_lookup_endpoint():
    """Verify POST /api/gleif-lookup endpoint returns 200 with level 2 ownership."""
    res = client.post("/api/gleif-lookup", json={"query": "549300PPXHEU2JF0AM85"})
    assert res.status_code == 200
    data = res.json()
    assert "level2_ownership" in data
    assert data["lei"] == "549300PPXHEU2JF0AM85"

def test_global_secrecy_and_fatf_risk_engine():
    """
    Verify high-risk jurisdiction (BVI, Panama, Cyprus, Cayman) adds +20 to risk score
    and flags: 'Cross-border secrecy corridor detected: Statutory EDD required under MLR 2017 Reg 33.'
    """
    sample_offshore_entity = {
        "company_id": "OFFSHORE-CORRIDOR-01",
        "company_name": "Secrecy Conduit Ltd",
        "entities": [
            {
                "id": "OFFSHORE-CORRIDOR-01",
                "name": "Secrecy Conduit Ltd",
                "type": "target_company",
                "jurisdiction": "United Kingdom",
                "is_individual": False
            },
            {
                "id": "BVI-HOLDING",
                "name": "Tortola Secrecy Holdings Ltd",
                "type": "corporate_entity",
                "jurisdiction": "British Virgin Islands",
                "is_individual": False
            }
        ],
        "relationships": [
            {
                "source": "BVI-HOLDING",
                "target": "OFFSHORE-CORRIDOR-01",
                "ownership_pct": 1.0,
                "nature_of_control": "100% Shareholding"
            }
        ]
    }

    engine = OwnershipGraphEngine(sample_offshore_entity)
    assessment = engine.assess_risk()

    # Base score should include +20 for BVI
    assert assessment["overall_score"] >= 30.0
    red_flag_texts = " ".join(assessment["red_flags"])
    assert "Cross-border secrecy corridor detected: Statutory EDD required under MLR 2017 Reg 33" in red_flag_texts
