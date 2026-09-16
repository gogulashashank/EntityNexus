from typing import Dict, Any, List
import datetime

def generate_nca_sar(analysis_results: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate an official, submission-ready Suspicious Activity Report (SAR) narrative
    formatted strictly according to UK National Crime Agency (NCA) guidance and
    Proceeds of Crime Act 2002 (POCA 2002) Part 7 requirements.
    
    Structure:
    - 6 Core Reporting Questions: Who, What, Where, When, Why, How
    - Statutory reporting legal baseline & thresholds (POCA 2002 ss.330-338 & MLR 2017)
    - Specific MLRO Recommendation (e.g. DAML Request).
    """
    company_name = analysis_results.get("company_name", "Unknown Entity")
    company_id = analysis_results.get("company_id", "N/A")
    registration_number = analysis_results.get("registration_number", "N/A")
    jurisdiction = analysis_results.get("jurisdiction", "United Kingdom")
    sector = analysis_results.get("business_sector", "Commercial")
    assessment = analysis_results.get("assessment", {})
    conflicts = analysis_results.get("conflicts", {})
    sanctions = analysis_results.get("sanctions_summary", {})
    graph = analysis_results.get("graph", {})
    ubos = assessment.get("ubos", [])
    red_flags = assessment.get("red_flags", [])
    cycles = assessment.get("cycles_detected", [])
    score = assessment.get("overall_score", 0.0)

    # Extract Key Persons (PEPs, Sanctioned, adverse)
    pep_list = [u for u in ubos if u.get("pep_status", False)]
    sanctioned_list = sanctions.get("sanctioned_parties_involved", [])
    flagged_nodes = [n.get("label", "") for n in graph.get("nodes", []) if n.get("pep_status") or n.get("color") in ["#ef4444", "#f59e0b"]]

    # 1. WHO
    who_parties = [f"Target Subject: {company_name} (Reg: {registration_number}, Jurisdiction: {jurisdiction})"]
    if pep_list:
        for p in pep_list:
            who_parties.append(f"Politically Exposed Person: {p['name']} ({p.get('jurisdiction', 'N/A')}, Effective Ownership: {p.get('effective_ownership_pct', 0)}% - {p.get('pep_details', 'Foreign/Domestic PEP')})")
    if sanctioned_list:
        for s in sanctioned_list:
            who_parties.append(f"Designated Sanctioned Entity/Person: {s['party_name']} (Direct/Indirect Interest: {s['effective_ownership_pct']}%, Reason: {s.get('sanction_advisory', 'Designated')})")
    if conflicts.get("has_critical_conflict"):
        for c in conflicts.get("findings", []):
            if c.get("severity") == "CRITICAL":
                who_parties.append(f"Active Adverse Litigation Defendant: {c['node_name']} (Opposing Defendant in Matter {c['matter_id']}: {c['matter_name']})")
    if len(who_parties) == 1:
        who_parties.append("Controllers / Directors recorded on registry; high intermediate opacity.")
    who_narrative = "\n".join([f"- {p}" for p in who_parties])

    # 2. WHAT
    what_narrative = (
        f"Proposed retainer / commercial activity within the '{sector}' sector. "
        f"The transaction structure involves multi-tier ownership chains with an overall financial crime risk score of {score}/100. "
        f"Total identified intermediary corporate layers: {assessment.get('corporate_entities_count', 0)} vehicle(s). "
        f"Total maximum structural depth: {assessment.get('max_structural_depth', 1)} tier(s)."
    )

    # 3. WHERE
    flagged_jurs = assessment.get("flagged_jurisdictions", [])
    all_jurs = list(set([n.get("jurisdiction") for n in graph.get("nodes", []) if n.get("jurisdiction")]))
    if not all_jurs:
        all_jurs = [jurisdiction]
    if flagged_jurs:
        jur_items = [f"{j.get('entity', '')} in {j.get('jurisdiction', '')} ({j.get('reason', '')})" for j in flagged_jurs]
        where_narrative = (
            f"Cross-border transactional and corporate routing traversing high-risk / secrecy jurisdictions: "
            f"{', '.join(jur_items)}. Full jurisdictional corridor: {' → '.join(all_jurs)}."
        )
    else:
        where_narrative = f"Corporate entities located primarily across: {', '.join(all_jurs)}."

    # 4. WHEN
    when_narrative = (
        f"Investigation triggered upon intake on {datetime.date.today().isoformat()}. "
        f"Entity incorporation date: {analysis_results.get('incorporation_date', 'Historical')}. "
        f"Layering entities established sequentially across offshore registry jurisdictions preceding major commercial capital transactions."
    )

    # 5. WHY
    why_points = []
    if cycles:
        why_points.append(f"Detection of artificial circular shareholding loops ([{' → '.join(cycles[0])} → {cycles[0][0]}]), consistent with capital layering, circular book-building, and concealment of beneficial owners under POCA 2002 s.328.")
    if sanctions.get("is_blocked_entity"):
        why_points.append(f"UK OFSI Sanctions Asset Freeze Violation: Target entity is subject to mandatory asset freezing under SAMLA 2018 ({sanctions.get('blocking_status')}).")
    if pep_list:
        why_points.append(f"Unmitigated Politically Exposed Person (PEP) control without documented commercial source of wealth (SoW) or plausible independent earnings trail.")
    if not any(u.get("is_ubo_threshold_met") for u in ubos) and not assessment.get("is_simplified_dd_eligible"):
        why_points.append("Deliberate fractionalization of share capital to prevent any natural person exceeding the 25% statutory UBO disclosure threshold.")
    if not why_points:
        why_points.append("Elevated corporate structural layering without substantiated commercial rationale or verified source of wealth.")
    why_narrative = "\n".join([f"- {pt}" for pt in why_points])

    # 6. HOW
    how_narrative = (
        f"Concealment achieved through nested shell companies, fiduciary nominee directors, "
        f"and offshore trust structures across multiple opaque legal regimes. "
        f"Ownership attribution required recursive mathematical decomposition across {assessment.get('corporate_entities_count', 0)} holding tier(s)."
    )

    # Recommended MLRO Action / DAML Request
    needs_daml = sanctions.get("is_blocked_entity") or score >= 75.0 or conflicts.get("has_critical_conflict")
    if needs_daml:
        recommended_action = (
            "SUBMIT DEFENSE AGAINST MONEY LAUNDERING (DAML) / SECTION 338 CONSENT REQUEST. "
            "Mandatory freeze on all retainer transactions and account onboarding. "
            "The firm must NOT deal with or facilitate movement of funds until statutory 7 working-day notice period expires or NCA DAML consent is formally granted."
        )
        daml_required = True
    else:
        recommended_action = (
            "STANDARD SUSPICION DISCLOSURE (INFORMATION ONLY). "
            "Report filed under Section 330 of POCA 2002. Apply Enhanced Due Diligence (EDD) and continuous monitoring. Onboarding paused pending MLRO final evaluation."
        )
        daml_required = False

    sar_full_text = f"""*** OFFICIAL SENSITIVE // UK FINANCIAL INTELLIGENCE UNIT ***
NATIONAL CRIME AGENCY (NCA) SUSPICIOUS ACTIVITY REPORT (SAR)

Reference Number: SAR-NCA-{datetime.date.today().strftime('%Y%m')}-{company_id.replace('-', '')}
Date of Generation: {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}
Reporting Institution: EntityNexus Institutional Compliance Engine
Statutory Basis: Proceeds of Crime Act 2002 (Part 7, Sections 330, 331, 338) & Terrorism Act 2000 (s.21A)

================================================================================
SECTION A: SUBJECT IDENTIFICATION (WHO)
================================================================================
{who_narrative}

================================================================================
SECTION B: PROPOSED ACTIVITY & SERVICES SOUGHT (WHAT)
================================================================================
{what_narrative}

================================================================================
SECTION C: JURISDICTIONAL CORRIDOR & LOCATION OF ASSETS (WHERE)
================================================================================
{where_narrative}

================================================================================
SECTION D: TIMELINE & CHRONOLOGY (WHEN)
================================================================================
{when_narrative}

================================================================================
SECTION E: GROUNDS FOR SUSPICION (WHY)
================================================================================
{why_narrative}

================================================================================
SECTION F: METHODOLOGY & VEHICLES OF CONCEALMENT (HOW)
================================================================================
{how_narrative}

================================================================================
SECTION G: MLRO DIRECTIVE & STATUTORY ACTION
================================================================================
RECOMMENDED ACTION: {recommended_action}
DAML REQUIRED: {'YES (S.338 POCA 2002 Consent Mandatory)' if daml_required else 'NO (Standard Intelligence Submission)'}
STATUTORY PENALTY ADVISORY: Section 333A POCA 2002 (Tipping-Off Offence) strictly prohibits disclosure of this report to the subject entity or third parties (punishable by up to 2 years imprisonment).
"""

    return {
        "sar_reference": f"SAR-NCA-{datetime.date.today().strftime('%Y%m')}-{company_id.replace('-', '')}",
        "generated_timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "statutory_basis": "POCA 2002 Part 7 (ss. 330-338) & MLR 2017",
        "daml_required": daml_required,
        "mlro_recommendation": recommended_action,
        "core_questions": {
            "who": who_narrative,
            "what": what_narrative,
            "where": where_narrative,
            "when": when_narrative,
            "why": why_narrative,
            "how": how_narrative
        },
        "full_sar_text": sar_full_text
    }
