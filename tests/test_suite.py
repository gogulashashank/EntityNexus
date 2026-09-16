import pytest
import sys
from pathlib import Path
from starlette.testclient import TestClient

# Ensure workspace root is in path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.engine import OwnershipGraphEngine
from entitynexus.backend.app import app


# ============================================================================
# 1. UNIT TESTS: RECURSIVE UBO % CALCULATION
# ============================================================================

def test_direct_ubo_calculation():
    """Verify direct single-tier shareholding attribution."""
    test_data = {
        "company_id": "TEST-DIR",
        "company_name": "Direct Test Ltd",
        "entities": [
            {"id": "TEST-DIR", "name": "Direct Test Ltd", "type": "target_company", "is_individual": False},
            {"id": "IND-1", "name": "Alice Green", "type": "individual", "is_individual": True, "jurisdiction": "United Kingdom"},
            {"id": "IND-2", "name": "Bob Blue", "type": "individual", "is_individual": True, "jurisdiction": "United Kingdom"}
        ],
        "relationships": [
            {"source": "IND-1", "target": "TEST-DIR", "ownership_pct": 0.60},
            {"source": "IND-2", "target": "TEST-DIR", "ownership_pct": 0.40}
        ]
    }
    engine = OwnershipGraphEngine(test_data)
    ubos = engine.calculate_ultimate_beneficial_ownership()

    alice = next(u for u in ubos if u["id"] == "IND-1")
    bob = next(u for u in ubos if u["id"] == "IND-2")

    assert alice["effective_ownership_pct"] == 60.0
    assert alice["is_ubo_threshold_met"] is True  # >= 25%

    assert bob["effective_ownership_pct"] == 40.0
    assert bob["is_ubo_threshold_met"] is True


def test_multi_tier_dilution():
    """
    Verify multi-tier indirect ownership dilution across 3 holding layers:
    IND (50%) -> HoldCo_A (80%) -> HoldCo_B (60%) -> Target
    Expected: 0.50 * 0.80 * 0.60 = 0.24 = 24.0% (< 25% threshold)
    """
    test_data = {
        "company_id": "TARGET-CO",
        "company_name": "Dilution Target Ltd",
        "entities": [
            {"id": "TARGET-CO", "name": "Dilution Target Ltd", "type": "target_company", "is_individual": False},
            {"id": "HOLD-B", "name": "HoldCo B Ltd", "type": "corporate_entity", "is_individual": False},
            {"id": "HOLD-A", "name": "HoldCo A Ltd", "type": "corporate_entity", "is_individual": False},
            {"id": "IND-MULTI", "name": "Charlie Brown", "type": "individual", "is_individual": True, "jurisdiction": "United Kingdom"}
        ],
        "relationships": [
            {"source": "HOLD-B", "target": "TARGET-CO", "ownership_pct": 0.60},
            {"source": "HOLD-A", "target": "HOLD-B", "ownership_pct": 0.80},
            {"source": "IND-MULTI", "target": "HOLD-A", "ownership_pct": 0.50}
        ]
    }
    engine = OwnershipGraphEngine(test_data)
    ubos = engine.calculate_ultimate_beneficial_ownership()

    charlie = next(u for u in ubos if u["id"] == "IND-MULTI")
    assert charlie["effective_ownership_pct"] == 24.0
    assert charlie["is_ubo_threshold_met"] is False


def test_multi_path_aggregation():
    """
    Verify that an individual holding stakes through two separate holding vehicles
    has their stakes aggregated correctly:
    Path 1: Owner (100%) -> HoldCo_1 (20%) -> Target  => 20%
    Path 2: Owner (50%)  -> HoldCo_2 (30%) -> Target  => 15%
    Aggregate Expected: 20% + 15% = 35% (>= 25% statutory UBO threshold)
    """
    test_data = {
        "company_id": "TARGET-AGG",
        "company_name": "Aggregate Target Ltd",
        "entities": [
            {"id": "TARGET-AGG", "name": "Aggregate Target Ltd", "type": "target_company", "is_individual": False},
            {"id": "HOLD-1", "name": "Vehicle 1 Ltd", "type": "corporate_entity", "is_individual": False},
            {"id": "HOLD-2", "name": "Vehicle 2 Ltd", "type": "corporate_entity", "is_individual": False},
            {"id": "IND-DUAL", "name": "Diana Prince", "type": "individual", "is_individual": True, "jurisdiction": "United Kingdom"}
        ],
        "relationships": [
            {"source": "HOLD-1", "target": "TARGET-AGG", "ownership_pct": 0.20},
            {"source": "HOLD-2", "target": "TARGET-AGG", "ownership_pct": 0.30},
            {"source": "IND-DUAL", "target": "HOLD-1", "ownership_pct": 1.00},
            {"source": "IND-DUAL", "target": "HOLD-2", "ownership_pct": 0.50}
        ]
    }
    engine = OwnershipGraphEngine(test_data)
    ubos = engine.calculate_ultimate_beneficial_ownership()

    diana = next(u for u in ubos if u["id"] == "IND-DUAL")
    assert diana["effective_ownership_pct"] == 35.0
    assert diana["is_ubo_threshold_met"] is True
    assert len(diana["paths"]) == 2


# ============================================================================
# 2. CIRCULAR OWNERSHIP & INFINITE LOOP PREVENTION
# ============================================================================

def test_circular_ownership_detection_and_no_infinite_recursion():
    """
    Verify that cyclical ownership (A owns B, B owns A) is detected
    and does not cause infinite recursion or stack overflows.
    """
    cyclic_data = {
        "company_id": "CYC-TARGET",
        "company_name": "Cyclic Corp Ltd",
        "entities": [
            {"id": "CYC-TARGET", "name": "Cyclic Corp Ltd", "type": "target_company", "is_individual": False},
            {"id": "SHELL-A", "name": "Shell Alpha Ltd", "type": "corporate_entity", "is_individual": False},
            {"id": "SHELL-B", "name": "Shell Beta Ltd", "type": "corporate_entity", "is_individual": False},
            {"id": "IND-CYC", "name": "Evan Wright", "type": "individual", "is_individual": True, "jurisdiction": "United Kingdom"}
        ],
        "relationships": [
            {"source": "SHELL-A", "target": "CYC-TARGET", "ownership_pct": 0.70},
            {"source": "SHELL-B", "target": "SHELL-A", "ownership_pct": 0.50},
            {"source": "SHELL-A", "target": "SHELL-B", "ownership_pct": 0.30},  # Circular loop!
            {"source": "IND-CYC", "target": "SHELL-A", "ownership_pct": 0.50}
        ]
    }
    engine = OwnershipGraphEngine(cyclic_data)
    cycles = engine.detect_circular_ownership()

    assert len(cycles) >= 1
    cycle_flattened = [item for sublist in cycles for item in sublist]
    assert "Shell Alpha Ltd" in cycle_flattened
    assert "Shell Beta Ltd" in cycle_flattened

    # Assess risk does not crash and applies circular penalty
    assessment = engine.assess_risk()
    assert any("Circular Ownership" in flag for flag in assessment["red_flags"])
    assert assessment["overall_score"] > 35.0


# ============================================================================
# 3. RISK SCORING BOUNDS & VERDICT BADGES
# ============================================================================

def test_risk_scoring_bounds_and_tier_classification():
    """Verify that composite scores stay within 0-100 and map to appropriate decision tiers."""
    clean_data = {
        "company_id": "CLEAN-01",
        "company_name": "Clean Domestic Co",
        "entities": [
            {"id": "CLEAN-01", "name": "Clean Domestic Co", "type": "target_company", "is_individual": False, "jurisdiction": "United Kingdom"},
            {"id": "IND-SAFE", "name": "Fiona Gallagher", "type": "individual", "is_individual": True, "jurisdiction": "United Kingdom"}
        ],
        "relationships": [
            {"source": "IND-SAFE", "target": "CLEAN-01", "ownership_pct": 1.00}
        ]
    }
    clean_engine = OwnershipGraphEngine(clean_data)
    clean_assessment = clean_engine.assess_risk()

    assert 0.0 <= clean_assessment["overall_score"] <= 100.0
    assert clean_assessment["risk_tier"] == "LOW"
    assert "APPROVE" in clean_assessment["acceptance_decision"]

    # High-Risk Offshore PEP case
    pep_data = {
        "company_id": "OFFSHORE-PEP",
        "company_name": "High Risk Offshore Ltd",
        "entities": [
            {"id": "OFFSHORE-PEP", "name": "High Risk Offshore Ltd", "type": "target_company", "is_individual": False, "jurisdiction": "United Kingdom"},
            {"id": "PAN-SHL", "name": "Panama Foundation", "type": "corporate_entity", "is_individual": False, "jurisdiction": "Panama"},
            {"id": "BVI-SHL", "name": "BVI Capital", "type": "corporate_entity", "is_individual": False, "jurisdiction": "British Virgin Islands"},
            {"id": "PEP-USER", "name": "Gennady Petrov", "type": "individual", "is_individual": True, "jurisdiction": "Cyprus", "pep_status": True, "pep_details": "Foreign PEP"}
        ],
        "relationships": [
            {"source": "BVI-SHL", "target": "OFFSHORE-PEP", "ownership_pct": 0.80},
            {"source": "PAN-SHL", "target": "BVI-SHL", "ownership_pct": 1.00},
            {"source": "PEP-USER", "target": "PAN-SHL", "ownership_pct": 1.00}
        ]
    }
    pep_engine = OwnershipGraphEngine(pep_data)
    pep_assessment = pep_engine.assess_risk()

    assert 0.0 <= pep_assessment["overall_score"] <= 100.0
    assert pep_assessment["overall_score"] >= 80.0
    assert pep_assessment["risk_tier"] == "HIGH / PROHIBITIVE"
    assert "DECLINE" in pep_assessment["acceptance_decision"] or "MLRO" in pep_assessment["acceptance_decision"]


# ============================================================================
# 4. FASTAPI ENDPOINT INTEGRATION TESTS
# ============================================================================

def test_api_analyze_endpoints():
    """Verify /api/analyze and /api/analyze-entity return HTTP 200 with schema structure."""
    client = TestClient(app)

    # 1. Test /api/entities
    res_list = client.get("/api/entities")
    assert res_list.status_code == 200
    entities = res_list.json()
    assert len(entities) >= 1
    assert "company_id" in entities[0]

    # 2. Test /api/analyze for Vanguard Maritime Group
    res_analyze = client.get("/api/analyze?company_id=VMG-909")
    assert res_analyze.status_code == 200
    data = res_analyze.json()

    # Schema integrity assertions
    assert data["company_id"] == "VMG-909"
    assert "assessment" in data
    assert "graph" in data
    assert "risk_memo_markdown" in data

    # Graph schema
    assert "nodes" in data["graph"]
    assert "links" in data["graph"]
    assert len(data["graph"]["nodes"]) > 0

    # Risk memo format
    assert "# FINANCIAL CRIME RISK ASSESSMENT" in data["risk_memo_markdown"]
    assert "EXECUTIVE SUMMARY" in data["risk_memo_markdown"]


def test_api_analyze_404_on_invalid_company():
    """Verify /api/analyze returns 404 when company does not exist."""
    client = TestClient(app)
    res = client.get("/api/analyze?company_id=NON-EXISTENT-XYZ-999")
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()


# ============================================================================
# 5. PLC / REGULATED INSTITUTION & SUBSIDIARY CLASSIFICATION TESTS
# ============================================================================

def test_plc_regulated_financial_institution_classification():
    """
    Verify UK MLR 2017 Reg 37 & JMLSG exemption for Public Listed / Regulated Entities:
    - Should not be penalized for 0 statutory natural-person UBOs
    - Sets statutory status to 'Public Listed / Regulated Entity (Simplified Due Diligence Eligible)'
    - Base risk score drops to LOW (<= 30 / 100)
    """
    from entitynexus.backend.live_client import resolve_cached_snapshot
    
    # 1. Test Barclays PLC (Direct Listed PLC)
    barclays_data = resolve_cached_snapshot("00002065")
    assert barclays_data is not None
    engine = OwnershipGraphEngine(barclays_data)
    assessment = engine.assess_risk()

    assert assessment["is_simplified_dd_eligible"] is True
    assert "Public Listed / Regulated Entity" in assessment["statutory_status"]
    assert assessment["overall_score"] <= 25.0
    assert assessment["risk_tier"] == "LOW"
    assert "APPROVE / SIMPLIFIED" in assessment["acceptance_decision"]
    assert any("Senior Managing Official recorded under Reg 5" in p for p in assessment["positive_factors"])


def test_wholly_owned_subsidiary_of_plc_and_lloyds_bank():
    """
    Verify Lloyds Bank PLC (00095922):
    - Wholly-owned subsidiary of Lloyds Banking Group plc (100% control)
    - Receives badge: 'Wholly-owned subsidiary of Lloyds Banking Group plc'
    - Simplified Due Diligence Eligible under MLR 2017 Reg 37
    - Low risk tier (<= 30.0) despite domestic PEP on governance board
    - SMO recorded under Reg 5
    """
    from entitynexus.backend.live_client import resolve_cached_snapshot

    # Test resolution via both Company Number and Company Name
    by_num = resolve_cached_snapshot("00095922")
    by_name = resolve_cached_snapshot("Lloyds")
    assert by_num is not None
    assert by_name is not None
    assert by_num["company_id"] == by_name["company_id"] == "00095922"

    engine = OwnershipGraphEngine(by_num)
    assessment = engine.assess_risk()

    assert assessment["wholly_owned_subsidiary_badge"] == "Wholly-owned subsidiary of Lloyds Banking Group plc"
    assert assessment["is_simplified_dd_eligible"] is True
    assert assessment["risk_tier"] == "LOW"
    assert assessment["overall_score"] <= 30.0

    memo = engine.generate_risk_memo(assessment)
    assert "Wholly-owned subsidiary of Lloyds Banking Group plc" in memo
    assert "Senior Managing Official recorded under Reg 5" in memo


def test_live_lookup_api_with_lloyds_bank_and_company_names():
    """Verify POST /api/live-lookup endpoint with company numbers and names."""
    client = TestClient(app)

    # 1. Lookup by registration number "00095922"
    res1 = client.post("/api/live-lookup", json={"company_number": "00095922"})
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["company_name"] == "LLOYDS BANK PLC"
    assert d1["assessment"]["risk_tier"] == "LOW"
    assert d1["assessment"]["wholly_owned_subsidiary_badge"] == "Wholly-owned subsidiary of Lloyds Banking Group plc"

    # 2. Lookup by name "Barclays"
    res2 = client.post("/api/live-lookup", json={"company_number": "Barclays"})
    assert res2.status_code == 200
    d2 = res2.json()
    assert "BARCLAYS" in d2["company_name"]
    assert d2["assessment"]["risk_tier"] == "LOW"

