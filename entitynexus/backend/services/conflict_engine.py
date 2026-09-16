import json
import difflib
from pathlib import Path
from typing import List, Dict, Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent

def normalize_text(text: str) -> str:
    """Normalize names for comparison."""
    if not text:
        return ""
    # Strip common corporate suffixes for cleaner matching
    cleaned = text.strip().lower()
    for suffix in ["limited", "ltd", "plc", "p.l.c.", "inc", "inc.", "corp", "llc", "bvi", "holding", "holdings"]:
        cleaned = cleaned.replace(suffix, "").strip()
    return cleaned

def check_matter_conflicts(graph_nodes: List[Dict[str, Any]], matters_file: Optional[str] = None) -> Dict[str, Any]:
    """
    Check extracted graph nodes and natural persons against the firm's active matters:
    - Direct Conflict (SRA Code of Conduct Rule 6.2): Graph node is an adverse party in active litigation/transaction.
      Severity: CRITICAL | Status: SRA_CONFLICT_BARRED
    - Information Barrier / Ethical Wall (SRA Rule 6.3): Graph node matches an active client name on another matter.
      Severity: WARNING | Status: ETHICAL_WALL_MANDATED
    """
    candidates = []
    if matters_file:
        candidates.append(Path(matters_file))
    candidates.extend([
        BASE_DIR / "data" / "firm_matters.json",
        BASE_DIR.parent / "backend" / "data" / "firm_matters.json",
        Path("backend/data/firm_matters.json"),
        Path("entitynexus/backend/data/firm_matters.json")
    ])

    matters_data = []
    for p in candidates:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    matters_data = json.load(f)
                    break
            except Exception:
                continue

    if not matters_data:
        return {
            "conflict_status": "CLEAR",
            "has_critical_conflict": False,
            "has_ethical_wall": False,
            "findings": []
        }

    findings = []
    has_critical = False
    has_warning = False

    for node in graph_nodes:
        node_name = node.get("label") or node.get("name") or ""
        node_id = node.get("id") or ""
        is_individual = node.get("is_individual", False)
        norm_node = normalize_text(node_name)

        if not node_name:
            continue

        for matter in matters_data:
            if matter.get("status", "ACTIVE").upper() != "ACTIVE":
                continue

            matter_id = matter.get("matter_id", "UNKNOWN")
            matter_name = matter.get("matter_name", "Unknown Matter")
            lead_partner = matter.get("lead_partner", "N/A")
            practice_area = matter.get("practice_area", "General")
            client_name = matter.get("client_name", "")
            norm_client = normalize_text(client_name)

            # 1. Check Direct Conflict (SRA Rule 6.2) against adverse_parties
            for adv in matter.get("adverse_parties", []):
                adv_name = adv.get("name", "")
                norm_adv = normalize_text(adv_name)

                # Direct match or fuzzy similarity >= 0.85
                similarity = difflib.SequenceMatcher(None, norm_node, norm_adv).ratio()
                is_exact_match = (node_name.strip().lower() == adv_name.strip().lower()) or (norm_node == norm_adv and len(norm_node) > 3)

                if is_exact_match or similarity >= 0.85:
                    has_critical = True
                    findings.append({
                        "node_id": node_id,
                        "node_name": node_name,
                        "matched_target": adv_name,
                        "match_type": "ADVERSE_PARTY",
                        "severity": "CRITICAL",
                        "status": "SRA_CONFLICT_BARRED",
                        "regulatory_rule": "SRA Code of Conduct Rule 6.2 (Direct Conflict of Interest)",
                        "matter_id": matter_id,
                        "matter_name": matter_name,
                        "lead_partner": lead_partner,
                        "practice_area": practice_area,
                        "adverse_role": adv.get("role", "Opposing Party"),
                        "adverse_jurisdiction": adv.get("jurisdiction", "N/A"),
                        "similarity_score": round(similarity if not is_exact_match else 1.0, 2),
                        "mandated_action": f"MANDATORY ONBOARDING BARRIER: Entity/Controller '{node_name}' is an active adverse defendant in {matter_id} ({matter_name}). Partner consultation with {lead_partner} and COLP required before any client engagement."
                    })

            # 2. Check Information Barrier / Ethical Wall (SRA Rule 6.3) against client_name
            client_sim = difflib.SequenceMatcher(None, norm_node, norm_client).ratio()
            is_client_exact = (node_name.strip().lower() == client_name.strip().lower()) or (norm_node == norm_client and len(norm_node) > 3)

            if is_client_exact or client_sim >= 0.88:
                has_warning = True
                findings.append({
                    "node_id": node_id,
                    "node_name": node_name,
                    "matched_target": client_name,
                    "match_type": "EXISTING_CLIENT",
                    "severity": "WARNING",
                    "status": "ETHICAL_WALL_MANDATED",
                    "regulatory_rule": "SRA Code of Conduct Rule 6.3 (Confidentiality & Information Barriers)",
                    "matter_id": matter_id,
                    "matter_name": matter_name,
                    "lead_partner": lead_partner,
                    "practice_area": practice_area,
                    "adverse_role": "Active Retained Firm Client",
                    "similarity_score": round(client_sim if not is_client_exact else 1.0, 2),
                    "mandated_action": f"ETHICAL WALL REQUIRED: '{node_name}' matches active retained client in {matter_id}. Erect information barriers between {lead_partner}'s team and the onboarding matter team."
                })

    if has_critical:
        conflict_status = "SRA_CONFLICT"
    elif has_warning:
        conflict_status = "ETHICAL_WALL"
    else:
        conflict_status = "CLEAR"

    return {
        "conflict_status": conflict_status,
        "has_critical_conflict": has_critical,
        "has_ethical_wall": has_warning,
        "findings": findings
    }
