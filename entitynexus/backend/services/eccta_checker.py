"""
EntityNexus — ECCTA 2023 Verification Checker
Evaluates compliance with the UK Economic Crime and Corporate Transparency Act 2023 (ECCTA).

Checks include:
1. Section 51 ECCTA: Corporate Director restrictions (prohibition on corporate directors unless all natural persons).
2. Registered Office address analysis: flags generic PO Boxes and mass-formation virtual address hubs lacking physical presence.
3. PSC & Officer Identity Verification: tracks whether PSCs have verified their identity with Companies House / Authorised Corporate Service Providers (ACSP).
"""

from typing import Dict, List, Any
import re

# Recognised high-risk mass-formation addresses / generic PO box patterns in the UK
MASS_FORMATION_KEYWORDS = [
    r"\bpo box\b",
    r"\bp\.o\. box\b",
    r"\bp\.o box\b",
    r"\bpost office box\b",
    r"\bsuite\s+\d+\b",
    r"\bkemp house\b",
    r"\b160 city road\b",
    r"\b71-75 shelton street\b",
    r"\bshelton street\b",
    r"\b20-22 wenlock road\b",
    r"\bwenlock road\b",
    r"\bcommercial presence\b",
    r"\bvirtual office\b",
    r"\bmail forwarding\b",
    r"\bmail drop\b",
    r"\bserviced office\b"
]

def evaluate_eccta_compliance(company_profile: Dict[str, Any], psc_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Evaluates corporate directors (s.51 ECCTA), registered address integrity,
    and PSC verification status.

    Returns:
    {
        "eccta_status": "VERIFIED" | "PENDING" | "NON_COMPLIANT",
        "status_badge": str,
        "eccta_risk_score": int (0-100),
        "verified_psc_count": int,
        "unverified_psc_count": int,
        "has_corporate_director": bool,
        "address_flagged": bool,
        "flags": List[Dict[str, Any]],
        "summary": str
    }
    """
    flags = []
    eccta_score = 0
    verified_psc_count = 0
    unverified_psc_count = 0

    # 1. Section 51 ECCTA: Corporate Director Restrictions
    officers = company_profile.get("officers", []) or company_profile.get("entities", [])
    has_corporate_director = False

    for officer in officers:
        role = str(officer.get("role") or officer.get("officer_role") or "").lower()
        is_indiv = officer.get("is_individual")
        # Check if officer is explicitly marked corporate or role indicates corporate director
        if "director" in role:
            if is_indiv is False or "corporate" in role or officer.get("type") in ["corporate", "corporate-director", "corporate_entity"]:
                has_corporate_director = True
                name = officer.get("name") or officer.get("label") or "Corporate Director"
                flags.append({
                    "code": "ECCTA_S51_CORPORATE_DIRECTOR",
                    "severity": "CRITICAL",
                    "target": name,
                    "description": f"Corporate director detected: '{name}'. ECCTA 2023 s.51 strictly restricts corporate directorships unless all directors of the corporate entity are natural persons registered with ACSP."
                })
                eccta_score += 40

    # 2. Registered Office Address Integrity (ECCTA registered office requirement: must be an 'appropriate address')
    reg_address = company_profile.get("registered_address") or company_profile.get("registered_office_address") or ""
    if isinstance(reg_address, dict):
        reg_address_str = " ".join(str(v) for v in reg_address.values() if v).lower()
    else:
        reg_address_str = str(reg_address).lower()

    address_flagged = False
    for pattern in MASS_FORMATION_KEYWORDS:
        if re.search(pattern, reg_address_str, re.IGNORECASE):
            address_flagged = True
            flags.append({
                "code": "ECCTA_INAPPROPRIATE_OFFICE_ADDRESS",
                "severity": "HIGH",
                "target": reg_address_str.title(),
                "description": f"Registered address matches mass-formation provider or generic PO box ('{pattern}'). ECCTA requires an 'appropriate address' where documents come to the attention of a person acting on behalf of the company."
            })
            eccta_score += 25
            break

    # 3. PSC & Officer Identity Verification
    for psc in psc_list:
        is_verified = psc.get("is_verified") or psc.get("identity_verified")
        psc_name = psc.get("name") or psc.get("label") or psc.get("entity_id") or "Unknown PSC"

        company_type = str(company_profile.get("company_type", "")).lower()
        co_name = str(company_profile.get("company_name", "")).lower()
        is_plc_target = company_type == "plc" or "plc" in co_name or "p.l.c." in co_name

        if psc.get("is_individual") is False:
            # Exempt institutional parents of UK PLCs from unverified corporate flags
            is_institutional_parent = is_plc_target or "plc" in psc_name.lower() or "bank" in psc_name.lower()
            if not is_verified and not is_institutional_parent:
                unverified_psc_count += 1
                flags.append({
                    "code": "ECCTA_UNVERIFIED_CORPORATE_PSC",
                    "severity": "HIGH",
                    "target": psc_name,
                    "description": f"Corporate PSC '{psc_name}' has not registered a verified natural person representative under ECCTA PSC verification mandate."
                })
                eccta_score += 20
            else:
                verified_psc_count += 1
        else:
            if is_verified is True:
                verified_psc_count += 1
            else:
                unverified_psc_count += 1
                flags.append({
                    "code": "ECCTA_UNVERIFIED_INDIVIDUAL_PSC",
                    "severity": "MEDIUM",
                    "target": psc_name,
                    "description": f"PSC '{psc_name}' has pending or missing ACSP identity verification under ECCTA 2023 identity verification mandate."
                })
                eccta_score += 15

    eccta_score = min(100, eccta_score)
    if has_corporate_director or eccta_score >= 50:
        eccta_status = "NON_COMPLIANT"
        status_badge = "🔴 UNVERIFIED / NON-COMPLIANT OFFICERS"
    elif unverified_psc_count > 0 or address_flagged:
        eccta_status = "PENDING"
        status_badge = "🟡 PENDING VERIFICATION"
    else:
        eccta_status = "VERIFIED"
        status_badge = "🟢 ID VERIFIED"

    summary = (
        f"ECCTA 2023 Assessment: {status_badge}. "
        f"{verified_psc_count} verified PSC(s), {unverified_psc_count} unverified. "
        f"{len(flags)} compliance flag(s) identified."
    )

    return {
        "eccta_status": eccta_status,
        "status_badge": status_badge,
        "eccta_risk_score": eccta_score,
        "verified_psc_count": verified_psc_count,
        "unverified_psc_count": unverified_psc_count,
        "has_corporate_director": has_corporate_director,
        "address_flagged": address_flagged,
        "flags": flags,
        "summary": summary
    }
