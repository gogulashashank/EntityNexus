"""
EntityNexus — Statutory Client and Matter Risk Assessment (CMRA) Generator
Strictly complies with SRA Guidance on Client & Matter Risk Assessments and
UK Money Laundering, Terrorist Financing and Transfer of Funds Regulations 2017 (MLR 2017):
- Regulation 28: Customer Due Diligence measures
- Regulation 28(12)/(13): Ongoing scrutiny & transaction source of funds
- Regulation 33: Mandatory Enhanced Due Diligence (EDD) triggers
"""

import datetime
from typing import Dict, Any, List, Optional

HIGH_RISK_JURISDICTIONS = {
    "iran", "democratic people's republic of korea", "north korea", "myanmar", "burma",
    "russia", "belarus", "syria", "yemen", "panama", "vanuatu", "cayman islands", "british virgin islands"
}

def generate_cmra_document(entity_data: Dict[str, Any], matter_inputs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Official SRA CMRA Document generator:
    Accepts:
      entity_data: dict (from corporate unwrapping / graph analysis)
      matter_inputs: {
          "matter_id": str,
          "fee_earner_name": str,
          "practice_area": str ("Corporate" / "Commercial Real Estate" / "Banking & Finance"),
          "deal_value_gbp": float,
          "funding_source": str,
          "origin_country": Optional[str],
          "destination_country": Optional[str],
          "is_cash_funded": Optional[bool]
      }
    """
    matter_id = matter_inputs.get("matter_id", f"MAT-{datetime.datetime.now().strftime('%Y%m%d%H%M')}")
    fee_earner = matter_inputs.get("fee_earner_name", "Senior Associate / Compliance Officer")
    practice_area = matter_inputs.get("practice_area", "Corporate & Commercial")
    deal_value = float(matter_inputs.get("deal_value_gbp", 0.0))
    funding_source = matter_inputs.get("funding_source", "Tier 1 UK Clearing Bank Wire Transfer")
    origin_country = matter_inputs.get("origin_country", "United Kingdom")
    is_cash_funded = bool(matter_inputs.get("is_cash_funded", False) or "cash" in funding_source.lower())

    company_name = entity_data.get("company_name", "Target Client Entity")
    company_id = entity_data.get("company_id", "N/A")
    registration_number = entity_data.get("registration_number", "N/A")
    jurisdiction = entity_data.get("jurisdiction", "United Kingdom")

    assessment = entity_data.get("assessment", {})
    client_risk_score = float(assessment.get("overall_score", 20.0))
    client_risk_tier = assessment.get("risk_tier", "LOW")
    ubos = assessment.get("ubos", [])
    red_flags = assessment.get("red_flags", [])
    sanctions_summary = entity_data.get("sanctions_summary", {})
    eccta = entity_data.get("eccta", {})
    is_simplified_eligible = assessment.get("is_simplified_dd_eligible", False)

    pep_ubos = [u for u in ubos if u.get("pep_status")]
    unverified_pscs = eccta.get("unverified_psc_count", 0)
    has_corporate_director = eccta.get("has_corporate_director", False)

    # 1. Matter Risk Calculation
    matter_risk_score = 15.0
    matter_risk_factors: List[str] = []

    # High risk practice areas
    if any(s in practice_area.lower() for s in ["real estate", "property", "m&a", "trust", "spv", "finance"]):
        matter_risk_score += 25.0
        matter_risk_factors.append(f"Sectoral Risk: {practice_area} carries inherently elevated ML/TF exposure under SRA Sectoral Risk Assessment.")

    # Transaction value thresholds (> £1,000,000 escalates)
    if deal_value > 10_000_000.0:
        matter_risk_score += 35.0
        matter_risk_factors.append(f"High-Value Transaction (£{deal_value:,.2f}) exceeding £10m institutional scrutiny threshold.")
    elif deal_value > 1_000_000.0:
        matter_risk_score += 25.0
        matter_risk_factors.append(f"Significant Consideration (£{deal_value:,.2f}) exceeding £1,000,000 SRA statutory threshold.")

    # Funding & Jurisdictional risk
    origin_clean = origin_country.strip().lower()
    if origin_clean in HIGH_RISK_JURISDICTIONS or any(hr in origin_clean for hr in HIGH_RISK_JURISDICTIONS):
        matter_risk_score += 30.0
        matter_risk_factors.append(f"Funding Origin ({origin_country}) classified as High-Risk Third Country under UK MLR 2017 Reg 33(1)(a).")

    if is_cash_funded:
        matter_risk_score += 40.0
        matter_risk_factors.append("Funding involves physical cash, anonymous instruments, or anomalous third-party conduits.")

    matter_risk_score = min(100.0, matter_risk_score)
    composite_risk_score = round((client_risk_score * 0.45) + (matter_risk_score * 0.55), 1)

    # 2. Statutory EDD Determination under MLR 2017 Reg 33
    edd_triggers: List[str] = []
    if deal_value > 1_000_000.0:
        edd_triggers.append("Transaction consideration exceeds £1,000,000 requiring enhanced transaction scrutiny (Reg 28(12)/(13))")
    if origin_clean in HIGH_RISK_JURISDICTIONS or any(hr in origin_clean for hr in HIGH_RISK_JURISDICTIONS):
        edd_triggers.append(f"Inward capital originating from High-Risk Third Country: {origin_country} (Reg 33(1)(a))")
    if pep_ubos:
        edd_triggers.append("Presence of Politically Exposed Person (PEP) / Family Member in beneficial ownership chain (Reg 33(1)(b))")
    if is_cash_funded:
        edd_triggers.append("Physical cash / untraceable funding channel (Reg 33(1)(f))")
    if unverified_pscs > 0 or has_corporate_director:
        edd_triggers.append("ECCTA 2023 Section 51 non-compliance or unverified beneficial ownership register (Reg 33(1)(g))")
    if sanctions_summary.get("is_blocked_entity"):
        edd_triggers.append("Designated Sanctioned Person or OFSI Aggregate Control threshold met (SAMLA 2018)")

    # Serious criminal / PEP / high risk sanctions triggers
    mandatory_high_risk_triggers = [t for t in edd_triggers if "High-Risk" in t or "PEP" in t or "cash" in t or "Sanctioned" in t or "ECCTA" in t]

    if mandatory_high_risk_triggers or (not is_simplified_eligible and (edd_triggers or composite_risk_score >= 55.0)):
        cmra_status = "ENHANCED_DUE_DILIGENCE"
        cmra_verdict = "ENHANCED DUE DILIGENCE (EDD) MANDATED"
    elif is_simplified_eligible and not mandatory_high_risk_triggers:
        cmra_status = "SIMPLIFIED_DUE_DILIGENCE"
        cmra_verdict = "SIMPLIFIED DUE DILIGENCE (SDD) ELIGIBLE"
    else:
        cmra_status = "STANDARD_DUE_DILIGENCE"
        cmra_verdict = "STANDARD DUE DILIGENCE (CDD)"

    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # Document Markdown
    markdown_doc = f"""# SRA STATUTORY CLIENT AND MATTER RISK ASSESSMENT (CMRA) FILE NOTE
**Law Firm Practice Acceptance & UK MLR 2017 Regulation 28 Compliance Record**

---

### **1. MATTER INTAKE PARTICULARS**
- **Matter Reference:** `{matter_id}`
- **Fee Earner / Responsible Lawyer:** {fee_earner}
- **Practice Area:** {practice_area}
- **Client Legal Name:** {company_name} (Reg No: {registration_number})
- **Transaction Consideration:** £{deal_value:,.2f} GBP
- **Funding Modality / Source:** {funding_source} (Origin: {origin_country})
- **Assessment Date:** {now_str}

---

### **2. COMPOSITE RISK & CDD DETERMINATION**
- **Statutory Decision:** **{cmra_verdict}**
- **Client Base Risk Score:** {client_risk_score}/100 ({client_risk_tier})
- **Matter Specific Risk Score:** {matter_risk_score}/100
- **Composite Risk Rating:** {composite_risk_score}/100

---

### **3. STATUTORY JUSTIFICATION & TRIGGER ANALYSIS (MLR 2017)**
**Mandatory EDD Statutory Triggers (Regulation 33):**
{chr(10).join([f"- ⚠️ {t}" for t in edd_triggers]) if edd_triggers else "- None. No statutory mandatory triggers under MLR 2017 Regulation 33."}

**Matter-Specific Risk Factors:**
{chr(10).join([f"- {f}" for f in matter_risk_factors]) if matter_risk_factors else "- Standard commercial parameters within ordinary course of business."}

---

### **4. MANDATORY MITIGATION MEASURES & SIGN-OFF**
1. **Source of Wealth (SoW) & Funds (SoF):** Corroborate original accumulation of funds and verify sending bank account name matches instructing client entity.
2. **Identity Verification:** Ensure all beneficial owners and directors hold verified ACSP identity verification under ECCTA 2023.
3. **Partner / MLRO Escalation:** {'Mandatory Partner & MLRO sign-off required prior to receipt of transaction monies.' if cmra_status == 'ENHANCED_DUE_DILIGENCE' else 'Standard Fee Earner file sign-off satisfactory.'}

---

### **5. SRA SIGN-OFF DECLARATION**
I confirm that I have conducted due inquiry into the instructing client entity, its ultimate beneficial ownership hierarchy, and the transactional parameters of this instruction pursuant to the SRA Code of Conduct Rules 6.1-6.3 and UK MLR 2017 Regulations 28 & 33.

**Fee Earner Signature:** ____________________________  **Date:** {datetime.datetime.now().strftime('%d/%m/%Y')}
**MLRO / Compliance Sign-off:** _______________________  **Date:** _________________
"""

    return {
        "matter_id": matter_id,
        "fee_earner_name": fee_earner,
        "practice_area": practice_area,
        "company_id": company_id,
        "company_name": company_name,
        "registration_number": registration_number,
        "deal_value_gbp": deal_value,
        "funding_source": funding_source,
        "origin_country": origin_country,
        "is_cash_funded": is_cash_funded,
        "client_risk_score": client_risk_score,
        "matter_risk_score": matter_risk_score,
        "composite_risk_score": composite_risk_score,
        "cmra_status": cmra_status,
        "cmra_verdict": cmra_verdict,
        "edd_triggers": edd_triggers,
        "matter_risk_factors": matter_risk_factors,
        "markdown_document": markdown_doc,
        "created_at": now_str
    }

def generate_cmra_assessment(
    analysis_data: Dict[str, Any],
    matter_type: str,
    deal_value_gbp: float,
    is_cash_funded: bool = False,
    origin_country: Optional[str] = None,
    destination_country: Optional[str] = None
) -> Dict[str, Any]:
    """Compatibility wrapper for legacy call pattern."""
    matter_inputs = {
        "practice_area": matter_type,
        "deal_value_gbp": deal_value_gbp,
        "is_cash_funded": is_cash_funded,
        "origin_country": origin_country or "United Kingdom",
        "destination_country": destination_country or "United Kingdom",
        "funding_source": "Cash / Bearer" if is_cash_funded else "Commercial Bank Wire Transfer"
    }
    doc = generate_cmra_document(analysis_data, matter_inputs)
    doc["markdown_note"] = doc["markdown_document"]
    doc["overall_cdd_level"] = doc["cmra_status"]
    doc["cdd_badge"] = doc["cmra_verdict"]
    doc["matter_type"] = matter_type
    doc["statutory_citations"] = [
        "SRA Code of Conduct Rules 6.1-6.3",
        "UK MLR 2017 Regulation 28 (Customer Due Diligence)",
        "UK MLR 2017 Regulation 33 (Enhanced Customer Due Diligence)",
        "ECCTA 2023 Section 51 (Corporate Directors Restrictions)"
    ]
    doc["mitigation_steps"] = [
        "Verify certified corporate registry extract within 30 days.",
        "Corroborate independent Source of Wealth (SoW) and Source of Funds (SoF).",
        "Conduct digital identity verification (IDVT) for PSCs.",
        "MLRO / Partner approval prior to transaction funding."
    ]
    return doc
