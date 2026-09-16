import pytest
import sys
from pathlib import Path
from starlette.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.app import app
from entitynexus.backend.engine import OwnershipGraphEngine
from entitynexus.backend.services.conflict_engine import check_matter_conflicts
from entitynexus.backend.services.sanctions_engine import assess_ofsi_aggregate_sanctions
from entitynexus.backend.services.sar_generator import generate_nca_sar


# ============================================================================
# 1. LEGAL CONFLICT OF INTEREST ENGINE (SRA RULES 6.1, 6.2, 6.3)
# ============================================================================

def test_sra_conflict_detection_adverse_defendant():
    """
    Test SRA Rule 6.2:
    Analyzing an entity with Viktor Kazakov or Oceanic Meridian Capital BVI Ltd
    must trigger CRITICAL SRA_CONFLICT_BARRED matching matter MAT-2025-0842.
    """
    nodes = [
        {"id": "TARGET", "label": "Vanguard Maritime Group Ltd", "is_individual": False},
        {"id": "PEP-01", "label": "Viktor Kazakov", "is_individual": True},
        {"id": "BVI-SHL", "label": "Oceanic Meridian Capital BVI Ltd", "is_individual": False}
    ]

    conflicts = check_matter_conflicts(nodes)
    assert conflicts["conflict_status"] == "SRA_CONFLICT"
    assert conflicts["has_critical_conflict"] is True
    assert len(conflicts["findings"]) >= 2

    # Check match details
    kazakov_finding = next(f for f in conflicts["findings"] if "Kazakov" in f["node_name"])
    assert kazakov_finding["severity"] == "CRITICAL"
    assert kazakov_finding["status"] == "SRA_CONFLICT_BARRED"
    assert kazakov_finding["matter_id"] == "MAT-2025-0842"
    assert "Eleanor Vance KC" in kazakov_finding["lead_partner"]
    assert "Opposing Defendant" in kazakov_finding["adverse_role"]


def test_sra_ethical_wall_existing_client():
    """
    Test SRA Rule 6.3:
    Analyzing an entity matching an active firm client (e.g. Apex Holdings Ltd)
    must trigger WARNING ETHICAL_WALL_MANDATED matching matter MAT-2025-0321.
    """
    nodes = [
        {"id": "APX-001", "label": "Apex Holdings Ltd", "is_individual": False},
        {"id": "IND-DIR", "label": "Sarah Jenkins", "is_individual": True}
    ]

    conflicts = check_matter_conflicts(nodes)
    assert conflicts["conflict_status"] == "ETHICAL_WALL"
    assert conflicts["has_ethical_wall"] is True

    apex_finding = next(f for f in conflicts["findings"] if "Apex" in f["node_name"])
    assert apex_finding["severity"] == "WARNING"
    assert apex_finding["status"] == "ETHICAL_WALL_MANDATED"
    assert apex_finding["matter_id"] == "MAT-2025-0321"
    assert "Marcus Ravenscroft" in apex_finding["lead_partner"]


def test_conflict_clear_when_no_match():
    """Verify that a benign entity with unrelated parties returns CLEAR."""
    nodes = [
        {"id": "CLEAN-CO", "label": "Northern Wind Utilities Limited", "is_individual": False},
        {"id": "DIR-CLEAN", "label": "Emily Watson", "is_individual": True}
    ]

    conflicts = check_matter_conflicts(nodes)
    assert conflicts["conflict_status"] == "CLEAR"
    assert conflicts["has_critical_conflict"] is False
    assert len(conflicts["findings"]) == 0


# ============================================================================
# 2. OFSI 50% AGGREGATE SANCTIONS & CONTROL ENGINE (UK SAMLA 2018)
# ============================================================================

def test_ofsi_aggregate_majority_ownership_triggers_asset_freeze():
    """
    Test UK SAMLA 2018 50% aggregate rule:
    Two sanctioned individuals holding 26% each (total 52%)
    must trigger is_blocked_entity = True (Aggregated Majority Ownership >50%).
    """
    raw_data = {
        "company_id": "TARGET-SANCTION",
        "company_name": "Target Maritime Ltd",
        "entities": [
            {"id": "TARGET-SANCTION", "name": "Target Maritime Ltd", "type": "target_company", "is_individual": False},
            {"id": "SANC-1", "name": "Designated Person A", "type": "individual", "is_individual": True, "sanction_status": True, "sanction_advisory": "UK OFSI Sanctions List"},
            {"id": "SANC-2", "name": "Designated Person B", "type": "individual", "is_individual": True, "sanction_status": True, "sanction_advisory": "UK OFSI Sanctions List"},
            {"id": "CLEAN-IND", "name": "Clean Investor C", "type": "individual", "is_individual": True, "sanction_status": False}
        ],
        "relationships": [
            {"source": "SANC-1", "target": "TARGET-SANCTION", "ownership_pct": 0.26, "nature_of_control": "26% Equity"},
            {"source": "SANC-2", "target": "TARGET-SANCTION", "ownership_pct": 0.26, "nature_of_control": "26% Equity"},
            {"source": "CLEAN-IND", "target": "TARGET-SANCTION", "ownership_pct": 0.48, "nature_of_control": "48% Equity"}
        ]
    }
    engine = OwnershipGraphEngine(raw_data)
    graph_data = engine.generate_d3_graph()
    ubos = engine.calculate_ultimate_beneficial_ownership()

    sanctions = assess_ofsi_aggregate_sanctions(graph_data, raw_data, ubos)
    assert sanctions["is_blocked_entity"] is True
    assert sanctions["aggregate_sanctioned_equity"] == 52.0
    assert "Aggregated Majority Ownership >50%" in sanctions["blocking_status"]
    assert len(sanctions["sanctioned_parties_involved"]) == 2


def test_ofsi_aggregate_minority_does_not_freeze_without_control():
    """
    Test that two sanctioned individuals holding 20% each (total 40%)
    do NOT trigger majority freeze if neither has de facto board control.
    """
    raw_data = {
        "company_id": "TARGET-MIN",
        "company_name": "Minority Sanctioned Holdings Ltd",
        "entities": [
            {"id": "TARGET-MIN", "name": "Minority Sanctioned Holdings Ltd", "type": "target_company", "is_individual": False},
            {"id": "SANC-1", "name": "Designated Person A", "type": "individual", "is_individual": True, "sanction_status": True},
            {"id": "SANC-2", "name": "Designated Person B", "type": "individual", "is_individual": True, "sanction_status": True},
            {"id": "CLEAN-IND", "name": "Majority Commercial Investor", "type": "individual", "is_individual": True, "sanction_status": False}
        ],
        "relationships": [
            {"source": "SANC-1", "target": "TARGET-MIN", "ownership_pct": 0.20, "nature_of_control": "20% Passive Non-Voting"},
            {"source": "SANC-2", "target": "TARGET-MIN", "ownership_pct": 0.20, "nature_of_control": "20% Passive Non-Voting"},
            {"source": "CLEAN-IND", "target": "TARGET-MIN", "ownership_pct": 0.60, "nature_of_control": "60% Controlling Shares"}
        ]
    }
    engine = OwnershipGraphEngine(raw_data)
    graph_data = engine.generate_d3_graph()
    ubos = engine.calculate_ultimate_beneficial_ownership()

    sanctions = assess_ofsi_aggregate_sanctions(graph_data, raw_data, ubos)
    assert sanctions["is_blocked_entity"] is False
    assert sanctions["aggregate_sanctioned_equity"] == 40.0
    assert sanctions["blocking_status"] == "MINORITY_SANCTIONED_EXPOSURE"


def test_ofsi_defacto_control_triggers_asset_freeze():
    """
    Test OFSI Control Test:
    Even with only 10% equity, if a designated person holds the right to
    appoint/remove the majority of the board or dominant influence,
    the entity is blocked.
    """
    raw_data = {
        "company_id": "TARGET-DOM",
        "company_name": "Dominance Target Ltd",
        "entities": [
            {"id": "TARGET-DOM", "name": "Dominance Target Ltd", "type": "target_company", "is_individual": False},
            {"id": "SANC-BOSS", "name": "Sanctioned Oligarch", "type": "individual", "is_individual": True, "sanction_status": True, "role": "Dominant Influence / Board Controller"},
            {"id": "CLEAN-PUB", "name": "Public Dispersed", "type": "corporate_entity", "is_individual": False, "sanction_status": False}
        ],
        "relationships": [
            {"source": "SANC-BOSS", "target": "TARGET-DOM", "ownership_pct": 0.10, "nature_of_control": "Right to appoint and remove majority of board"},
            {"source": "CLEAN-PUB", "target": "TARGET-DOM", "ownership_pct": 0.90, "nature_of_control": "Dispersed Equity"}
        ]
    }
    engine = OwnershipGraphEngine(raw_data)
    graph_data = engine.generate_d3_graph()
    ubos = engine.calculate_ultimate_beneficial_ownership()

    sanctions = assess_ofsi_aggregate_sanctions(graph_data, raw_data, ubos)
    assert sanctions["is_blocked_entity"] is True
    assert "De Facto Control" in sanctions["blocking_status"]


# ============================================================================
# 3. AUTOMATED NCA SUSPICIOUS ACTIVITY REPORT (SAR) GENERATOR (POCA 2002)
# ============================================================================

def test_nca_sar_generator_structure_and_six_questions():
    """
    Verify NCA SAR generator produces structured fields:
    - 6 Core questions (Who, What, Where, When, Why, How)
    - Reference Number
    - MLRO directive / DAML requirement
    """
    mock_analysis = {
        "company_id": "VMG-909",
        "company_name": "Vanguard Maritime Group Ltd",
        "registration_number": "08914522",
        "incorporation_date": "2019-03-14",
        "jurisdiction": "United Kingdom",
        "business_sector": "Offshore Logistics & Freight Transport",
        "assessment": {
            "overall_score": 85.0,
            "corporate_entities_count": 3,
            "max_structural_depth": 4,
            "cycles_detected": [["Aegis Maritime (Cyprus) Limited", "Oceanic Meridian Capital BVI Ltd"]],
            "flagged_jurisdictions": [{"entity": "Oceanic Meridian", "jurisdiction": "British Virgin Islands", "reason": "Secrecy haven"}],
            "ubos": [
                {"name": "Viktor Kazakov", "jurisdiction": "Cyprus", "effective_ownership_pct": 68.0, "is_ubo_threshold_met": True, "pep_status": True, "pep_details": "Ex-Deputy Minister"}
            ]
        },
        "conflicts": {
            "has_critical_conflict": True,
            "findings": [{"severity": "CRITICAL", "node_name": "Viktor Kazakov", "matter_id": "MAT-2025-0842", "matter_name": "Silvergate Maritime Recovery"}]
        },
        "sanctions_summary": {
            "is_blocked_entity": False,
            "sanctioned_parties_involved": []
        },
        "graph": {"nodes": []}
    }

    sar = generate_nca_sar(mock_analysis)

    assert "SAR-NCA-" in sar["sar_reference"]
    assert sar["daml_required"] is True
    assert "DAML" in sar["mlro_recommendation"]

    # Test 6 Core Questions
    q = sar["core_questions"]
    assert len(q["who"]) > 0 and "Viktor Kazakov" in q["who"]
    assert len(q["what"]) > 0 and "Offshore Logistics" in q["what"]
    assert len(q["where"]) > 0 and "British Virgin Islands" in q["where"]
    assert len(q["when"]) > 0 and "2019-03-14" in q["when"]
    assert len(q["why"]) > 0 and "circular" in q["why"].lower()
    assert len(q["how"]) > 0 and "nested shell" in q["how"].lower()

    # Full text formatted with NCA standard headers
    assert "*** OFFICIAL SENSITIVE // UK FINANCIAL INTELLIGENCE UNIT ***" in sar["full_sar_text"]
    assert "SECTION A: SUBJECT IDENTIFICATION (WHO)" in sar["full_sar_text"]
    assert "SECTION G: MLRO DIRECTIVE & STATUTORY ACTION" in sar["full_sar_text"]


# ============================================================================
# 4. FULL API END-TO-END INTEGRATION WITH ENTERPRISE PAYLOAD
# ============================================================================

def test_api_analyze_returns_enterprise_payload():
    """Verify that /api/analyze returns conflicts, sanctions_summary, and sar_report."""
    client = TestClient(app)
    res = client.get("/api/analyze?company_id=VMG-909")
    assert res.status_code == 200
    data = res.json()

    # Enterprise keys present
    assert "conflicts" in data
    assert "sanctions_summary" in data
    assert "sar_report" in data

    # VMG-909 conflict assertion
    assert data["conflicts"]["conflict_status"] == "SRA_CONFLICT"
    assert data["conflicts"]["has_critical_conflict"] is True

    # VMG-909 SAR assertion (Score >= 60 triggers SAR)
    assert data["sar_report"] is not None
    assert data["sar_report"]["daml_required"] is True
