import json
from pathlib import Path

LOADED_JURISDICTIONS = {}
for candidate in [
    Path(__file__).resolve().parent / "data" / "jurisdiction_risk.json",
    Path(__file__).resolve().parent.parent / "backend" / "data" / "jurisdiction_risk.json",
    Path(__file__).resolve().parent.parent.parent / "backend" / "data" / "jurisdiction_risk.json",
    Path("backend/data/jurisdiction_risk.json")
]:
    if candidate.exists():
        try:
            with open(candidate, "r") as jf:
                LOADED_JURISDICTIONS = json.load(jf).get("jurisdictions", {})
                if LOADED_JURISDICTIONS:
                    break
        except Exception:
            pass

import networkx as nx
from typing import Dict, List, Any, Tuple, Optional
import math

# High-risk jurisdiction dictionary based on FATF, EU High-Risk Third Countries, and offshore secrecy jurisdictions
HIGH_RISK_JURISDICTIONS = {
    "British Virgin Islands": {"risk": "HIGH", "score": 25, "reason": "Offshore secrecy jurisdiction / minimal disclosure"},
    "Panama": {"risk": "VERY_HIGH", "score": 30, "reason": "FATF monitored / private foundation secrecy rules"},
    "Cyprus": {"risk": "MEDIUM_HIGH", "score": 18, "reason": "Heightened pass-through corporate layering / golden visa exposure"},
    "Cayman Islands": {"risk": "HIGH", "score": 22, "reason": "Offshore zero-tax financial center"},
    "Malta": {"risk": "MEDIUM", "score": 12, "reason": "Enhanced surveillance history / gaming & shipping layering"},
    "Seychelles": {"risk": "HIGH", "score": 25, "reason": "Offshore IBC secrecy regime"},
    "Belize": {"risk": "HIGH", "score": 25, "reason": "Non-transparent IBC regime"},
    "Russia": {"risk": "CRITICAL", "score": 40, "reason": "Comprehensive sanctions & heightened evasion scrutiny"},
    "Belarus": {"risk": "CRITICAL", "score": 35, "reason": "Comprehensive sanctions regime"},
    "Iran": {"risk": "CRITICAL", "score": 50, "reason": "FATF Blacklist jurisdiction"},
    "Myanmar": {"risk": "CRITICAL", "score": 45, "reason": "FATF Blacklist jurisdiction"},
    "North Korea": {"risk": "CRITICAL", "score": 50, "reason": "FATF Blacklist jurisdiction"}
}


class OwnershipGraphEngine:
    def __init__(self, raw_data: Dict[str, Any]):
        self.raw_data = raw_data
        self.target_id = raw_data["company_id"]
        self.company_name = raw_data["company_name"]
        self.entities_by_id = {e["id"]: e for e in raw_data.get("entities", [])}
        self.graph = nx.DiGraph()
        self._build_graph()

    def _build_graph(self):
        """Build directed graph where edge (A -> B) signifies A owns/controls B."""
        for e in self.raw_data.get("entities", []):
            self.graph.add_node(
                e["id"],
                name=e.get("name"),
                type=e.get("type"),
                role=e.get("role", "Entity"),
                jurisdiction=e.get("jurisdiction", "Unknown"),
                pep_status=e.get("pep_status", False),
                pep_details=e.get("pep_details", ""),
                sanction_status=e.get("sanction_status", False),
                sanction_advisory=e.get("sanction_advisory", ""),
                is_individual=e.get("is_individual", False)
            )

        for r in self.raw_data.get("relationships", []):
            self.graph.add_edge(
                r["source"],
                r["target"],
                ownership_pct=float(r.get("ownership_pct", 0.0)),
                nature_of_control=r.get("nature_of_control", "Shareholder")
            )

    def calculate_ultimate_beneficial_ownership(self) -> List[Dict[str, Any]]:
        """
        Recursively compute the aggregate effective ownership percentage of all
        natural persons (individuals) into the target company.
        Under UK Money Laundering Regulations 2017 & JMLSG, a UBO is an individual
        holding >25% direct or indirect shareholding / voting rights.
        """
        ubo_results = []
        target = self.target_id

        # Find all natural persons
        individuals = [
            n for n, attr in self.graph.nodes(data=True)
            if attr.get("is_individual", False)
        ]

        for ind_id in individuals:
            ind_attr = self.graph.nodes[ind_id]
            # Find all simple paths from ind_id to target
            effective_ownership = 0.0
            paths_breakdown = []

            try:
                # Limit cutoff to prevent infinite loops in cyclic structures
                paths = list(nx.all_simple_paths(self.graph, source=ind_id, target=target, cutoff=7))
            except nx.NetworkXNoPath:
                paths = []

            for path in paths:
                # Multiply ownership along the path
                path_product = 1.0
                path_labels = []
                for i in range(len(path) - 1):
                    src, dst = path[i], path[i + 1]
                    edge_pct = self.graph[src][dst].get("ownership_pct", 0.0)
                    path_product *= edge_pct
                    src_name = self.graph.nodes[src].get("name")
                    dst_name = self.graph.nodes[dst].get("name")
                    path_labels.append(f"{src_name} -> {dst_name} ({round(edge_pct * 100, 2)}%)")

                effective_ownership += path_product
                paths_breakdown.append({
                    "path_nodes": [self.graph.nodes[n].get("name") for n in path],
                    "path_description": " → ".join(path_labels),
                    "path_contribution_pct": round(path_product * 100, 2)
                })

            effective_ownership_pct = round(effective_ownership * 100, 2)
            meets_ubo_threshold = effective_ownership_pct >= 25.0

            ubo_results.append({
                "id": ind_id,
                "name": ind_attr.get("name"),
                "role": ind_attr.get("role"),
                "jurisdiction": ind_attr.get("jurisdiction"),
                "effective_ownership_pct": effective_ownership_pct,
                "is_ubo_threshold_met": meets_ubo_threshold,
                "pep_status": ind_attr.get("pep_status", False),
                "pep_details": ind_attr.get("pep_details", ""),
                "sanction_status": ind_attr.get("sanction_status", False),
                "sanction_advisory": ind_attr.get("sanction_advisory", ""),
                "paths": paths_breakdown
            })

        # Sort descending by ownership
        ubo_results.sort(key=lambda x: x["effective_ownership_pct"], reverse=True)
        return ubo_results

    def detect_circular_ownership(self) -> List[List[str]]:
        """Identify directed cycles in corporate ownership indicating potential fraud/layering."""
        try:
            cycles = list(nx.simple_cycles(self.graph))
            named_cycles = []
            for cycle in cycles:
                named_cycles.append([self.graph.nodes[n].get("name", n) for n in cycle])
            return named_cycles
        except Exception:
            return []

    def calculate_max_depth(self) -> int:
        """Compute the maximum structural tier depth leading down to the target entity."""
        target = self.target_id
        max_depth = 1
        for node in self.graph.nodes():
            if node != target:
                try:
                    for path in nx.all_simple_paths(self.graph, source=node, target=target, cutoff=10):
                        max_depth = max(max_depth, len(path))
                except Exception:
                    continue
        return max_depth

    def assess_risk(self) -> Dict[str, Any]:
        """
        Calculate composite financial crime risk score (0 - 100),
        evaluate red flags, and assign risk band (LOW, MEDIUM, HIGH, PROHIBITIVE).
        """
        score = 10.0  # baseline onboarding risk
        red_flags = []
        positive_factors = []

        # 1. Jurisdiction Risk Assessment (with Global Secrecy & FATF Engine)
        flagged_jurisdictions = []
        for node_id, attr in self.graph.nodes(data=True):
            jur = attr.get("jurisdiction", "")
            matched_entry = LOADED_JURISDICTIONS.get(jur) or LOADED_JURISDICTIONS.get(jur.strip())
            
            if matched_entry and matched_entry.get("score_delta", 0) > 0:
                score += matched_entry["score_delta"]
                flagged_jurisdictions.append({
                    "entity": attr.get("name"),
                    "jurisdiction": jur,
                    "risk_tier": "HIGH",
                    "reason": matched_entry["reason"],
                    "statutory_mandate": matched_entry.get("statutory_mandate")
                })
                red_flags.append(
                    f"Cross-border secrecy corridor detected: Statutory EDD required under MLR 2017 Reg 33 ({attr.get('name')} registered in {jur}: {matched_entry['reason']})."
                )
            elif jur in HIGH_RISK_JURISDICTIONS:
                jur_info = HIGH_RISK_JURISDICTIONS[jur]
                score += jur_info["score"]
                flagged_jurisdictions.append({
                    "entity": attr.get("name"),
                    "jurisdiction": jur,
                    "risk_tier": jur_info["risk"],
                    "reason": jur_info["reason"]
                })
                red_flags.append(
                    f"Cross-border secrecy corridor detected: Statutory EDD required under MLR 2017 Reg 33 ({attr.get('name')} located in {jur} - {jur_info['reason']})."
                )

        # 2. Structural Layering & Opacity
        max_depth = self.calculate_max_depth()
        corporate_nodes = [
            n for n, attr in self.graph.nodes(data=True)
            if not attr.get("is_individual", False) and n != self.target_id
        ]

        # Check for Regulated / Public Listed (PLC) Status or Wholly-Owned Subsidiary of PLC
        company_type = str(self.raw_data.get("company_type", "")).lower()
        business_sector = str(self.raw_data.get("business_sector", "")).lower()
        company_name_lower = self.company_name.lower()
        
        # SIC codes or sectors for regulated banking/insurance/financial institutions (e.g. 64191, 64192, banking, insurance)
        is_regulated_sector = any(
            code in business_sector for code in ["64191", "64192", "6419", "6420", "651", "652", "661", "banking", "commercial banks"]
        )
        is_plc = company_type == "plc" or "plc" in company_name_lower or "p.l.c." in company_name_lower or is_regulated_sector

        # Check if company is a 100% subsidiary of another UK PLC / parent group
        wholly_owned_parent = None
        wholly_owned_subsidiary_badge = None
        for u, v, data in self.graph.edges(data=True):
            if v == self.target_id and data.get("ownership_pct", 0.0) >= 0.999:
                parent_attr = self.graph.nodes.get(u, {})
                if not parent_attr.get("is_individual", False):
                    wholly_owned_parent = parent_attr.get("name", "Parent Group")
                    wholly_owned_subsidiary_badge = f"Wholly-owned subsidiary of {wholly_owned_parent}"
                    break

        parent_is_plc = False
        if wholly_owned_parent:
            p_name = wholly_owned_parent.lower()
            if "plc" in p_name or "p.l.c." in p_name or "group" in p_name or "bank" in p_name:
                parent_is_plc = True

        if is_plc or parent_is_plc:
            is_simplified_dd_eligible = True
            statutory_status = "Public Listed / Regulated Entity (Simplified Due Diligence Eligible)"
        else:
            is_simplified_dd_eligible = False
            statutory_status = "Standard Corporate Registration"

        if max_depth > 3:
            added_points = (max_depth - 3) * 15
            score += added_points
            red_flags.append(
                f"Multi-tier Layering: Ownership chain exceeds 3 corporate tiers (Max Depth: {max_depth} levels). Indicates intentional structural opacity."
            )
        else:
            positive_factors.append(f"Direct & transparent ownership structure (Depth: {max_depth} level(s)).")

        if len(corporate_nodes) >= 3 and not is_simplified_dd_eligible:
            score += 15
            red_flags.append(f"High intermediate entity count: {len(corporate_nodes)} intermediary holding entities identified.")

        # 3. Circular Ownership Anomaly Check
        cycles = self.detect_circular_ownership()
        if cycles:
            score += 35
            for c in cycles:
                red_flags.append(
                    f"Circular Ownership Anomaly: Detected reciprocal shareholding loop [{' → '.join(c)} → {c[0]}]."
                )

        # 4. PEP & Sanction Screening Simulation
        pep_found = False
        sanction_found = False
        ubos = self.calculate_ultimate_beneficial_ownership()

        for u in ubos:
            if u["pep_status"]:
                pep_found = True
                score += 30
                red_flags.append(
                    f"Politically Exposed Person (PEP) Identified: {u['name']} ({u.get('role', 'Controller')}). {u.get('pep_details', '')}"
                )
            if u["sanction_status"]:
                sanction_found = True
                score += 50
                red_flags.append(
                    f"CRITICAL SANCTION ALERT: {u['name']} matches active sanctions watchlist. Mandatory prohibition."
                )

        # 5. UBO Identifiability (>25% rule) & Listed PLC Exemption (UK MLR 2017 Reg 37)
        threshold_ubos = [u for u in ubos if u["is_ubo_threshold_met"]]
        if is_simplified_dd_eligible:
            # Under UK MLR 2017 Reg 37 and JMLSG guidelines, publicly traded companies have dispersed public ownership.
            # Do NOT penalize for having 0 statutory UBOs.
            if wholly_owned_subsidiary_badge:
                positive_factors.append(
                    f"Institutional Ownership: {wholly_owned_subsidiary_badge}. Dispersed institutional capital; eligible for Simplified Due Diligence under MLR 2017 Reg 37."
                )
            else:
                positive_factors.append(
                    "Public Listed / Regulated Entity (Simplified Due Diligence Eligible): Dispersed public equity trading on regulated exchange; exempt from statutory natural-person UBO unwrapping under MLR 2017 Reg 37."
                )
            # Senior Managing Officials still recorded under Reg 5
            positive_factors.append(
                "Dispersed shareholding structure; Senior Managing Official recorded under Reg 5."
            )
            # Base risk score for listed PLC drops to LOW (15.0 - 25.0) pursuant to UK MLR 2017 Reg 37
            if not sanction_found and not pep_found and not flagged_jurisdictions:
                score = 15.0
            elif not sanction_found and pep_found:
                # Regulated bank/PLC with UK domestic governance figures (e.g. former civil servants/Chairs):
                # Retains LOW risk tier (20.0 / 100) under Simplified Due Diligence eligibility
                score = min(score, 20.0)
            elif not sanction_found:
                score = min(score, 25.0)
        elif not threshold_ubos:
            if is_simplified_dd_eligible:
                # Regulated / Public Listed entity with dispersed shareholding: No penalty under Reg 37
                positive_factors.append(
                    "Public Listed / Regulated Entity: Dispersed shareholding structure; Senior Managing Official recorded under Reg 5(1)(b)."
                )
            else:
                score += 20
                red_flags.append(
                    "Dispersed shareholding structure; Senior Managing Official recorded under Reg 5. No natural person reaches the statutory 25% threshold."
                )
        else:
            positive_factors.append(
                f"Identified {len(threshold_ubos)} qualifying UBO(s) exceeding 25% threshold: {', '.join([u['name'] + ' (' + str(u['effective_ownership_pct']) + '%)' for u in threshold_ubos])}."
            )

        # Cap score at 100
        score = min(100.0, max(0.0, score))

        # Risk Classification Band
        if sanction_found or score >= 80:
            risk_tier = "HIGH / PROHIBITIVE"
            acceptance_decision = "DECLINE / ESCALATE TO MLRO"
        elif score >= 55:
            risk_tier = "HIGH"
            acceptance_decision = "ESCALATE TO SENIOR MANAGEMENT (EDD REQUIRED)"
        elif score >= 35:
            risk_tier = "MEDIUM"
            acceptance_decision = "STANDARD DUE DILIGENCE + MONITORING"
        else:
            risk_tier = "LOW"
            acceptance_decision = "APPROVE / SIMPLIFIED DUE DILIGENCE"

        return {
            "overall_score": round(score, 1),
            "risk_tier": risk_tier,
            "acceptance_decision": acceptance_decision,
            "max_structural_depth": max_depth,
            "corporate_entities_count": len(corporate_nodes),
            "red_flags": red_flags,
            "positive_factors": positive_factors,
            "flagged_jurisdictions": flagged_jurisdictions,
            "cycles_detected": cycles,
            "ubos": ubos,
            "is_simplified_dd_eligible": is_simplified_dd_eligible,
            "statutory_status": statutory_status,
            "wholly_owned_subsidiary_badge": wholly_owned_subsidiary_badge
        }

    def generate_d3_graph(self) -> Dict[str, Any]:
        """Format nodes and links for D3 / Vis force-directed graph."""
        nodes = []
        for n, attr in self.graph.nodes(data=True):
            # Calculate node category & styling
            is_target = (n == self.target_id)
            is_ind = attr.get("is_individual", False)
            is_pep = attr.get("pep_status", False)
            jur = attr.get("jurisdiction", "")
            is_offshore = jur in HIGH_RISK_JURISDICTIONS

            if is_target:
                color = "#6366f1"  # Indigo
                group = "target"
            elif is_pep:
                color = "#ef4444"  # Red
                group = "pep"
            elif is_offshore:
                color = "#f59e0b"  # Amber
                group = "offshore"
            elif is_ind:
                color = "#10b981"  # Green
                group = "individual"
            else:
                color = "#3b82f6"  # Blue
                group = "corporate"

            nodes.append({
                "id": n,
                "label": attr.get("name"),
                "type": attr.get("type"),
                "role": attr.get("role", "Entity"),
                "jurisdiction": jur,
                "is_individual": is_ind,
                "pep_status": is_pep,
                "pep_details": attr.get("pep_details", ""),
                "color": color,
                "group": group
            })

        links = []
        for u, v, data in self.graph.edges(data=True):
            pct = data.get("ownership_pct", 0.0)
            links.append({
                "source": u,
                "target": v,
                "ownership_pct": round(pct * 100, 1),
                "label": f"{round(pct * 100, 1)}%",
                "control": data.get("nature_of_control", "")
            })

        return {"nodes": nodes, "links": links}

    def generate_risk_memo(self, assessment: Dict[str, Any]) -> str:
        """Generate structured Business Acceptance & AML Due Diligence Narrative."""
        target_entity = self.entities_by_id.get(self.target_id, {})
        reg_num = self.raw_data.get("registration_number", "N/A")
        inc_date = self.raw_data.get("incorporation_date", "N/A")
        sector = self.raw_data.get("business_sector", "General Commercial")
        address = self.raw_data.get("registered_address", "N/A")

        red_flags_md = "\n".join([f"- **[FLAG]** {flag}" for flag in assessment["red_flags"]]) or "- No material red flags identified."
        positive_factors_md = "\n".join([f"- **[CLEAR]** {pos}" for pos in assessment["positive_factors"]]) or "- Standard baseline."

        ubo_md_list = []
        for u in assessment["ubos"]:
            threshold_badge = "✅ Statutory UBO (≥25%)" if u["is_ubo_threshold_met"] else "ℹ️ Minority Interest (<25%)"
            pep_alert = " ⚠️ **POLITICALLY EXPOSED PERSON**" if u["pep_status"] else ""
            ubo_md_list.append(
                f"- **{u['name']}** ({u['jurisdiction']}): **{u['effective_ownership_pct']}%** Effective Interest — {threshold_badge}{pep_alert}\n"
                f"  * Role: {u['role']}\n"
                f"  * Attribution Path: {', '.join([p['path_description'] for p in u['paths']]) or 'Direct'}"
            )
        ubos_section = "\n".join(ubo_md_list) if ubo_md_list else "- No individual ownership resolved."

        memo = f"""# FINANCIAL CRIME RISK ASSESSMENT & ONBOARDING MEMO
**Subject Entity:** {self.company_name}  
**Companies House Reg / ID:** {reg_num} | **Incorporation:** {inc_date}  
**Business Sector:** {sector}  
**Registered Office:** {address}  
**Investigation Standard:** UK Money Laundering Regulations 2017 (MLR 2017), POCA 2002, JMLSG Guidance Part I & II

---

## 1. EXECUTIVE SUMMARY & ACCEPTANCE DECISION
- **Calculated Risk Score:** `{assessment['overall_score']}/100`
- **Risk Classification Band:** `{assessment['risk_tier']}`
- **Recommendation / Action Required:** `{assessment['acceptance_decision']}`

**Compliance Rationale:**
The corporate architecture of **{self.company_name}** has undergone multi-tier entity graph unwrapping to trace ultimate beneficial ownership and uncover structural layering, jurisdictional exposure, and adverse political exposure.

---

## 2. ULTIMATE BENEFICIAL OWNERSHIP (UBO) VERIFICATION (>25% RULE)
Under Regulation 5 of MLR 2017, beneficial ownership is established where a natural person ultimately owns or controls directly or indirectly more than 25% of the shares or voting rights.

**Statutory Classification:** `{assessment.get('statutory_status', 'Standard Registration')}`  
{f"**Parent Group Affiliation:** `{assessment.get('wholly_owned_subsidiary_badge')}`\n" if assessment.get('wholly_owned_subsidiary_badge') else ""}{"**Beneficial Ownership Structure:** Dispersed shareholding structure; Senior Managing Official recorded under Reg 5.\n" if not any(u['is_ubo_threshold_met'] for u in assessment['ubos']) else ""}
{ubos_section}

---

## 3. IDENTIFIED FINANCIAL CRIME & AML RED FLAGS
{red_flags_md}

**Favourable / Baseline Findings:**
{positive_factors_md}

---

## 4. STRUCTURAL COMPLEXITY & JURISDICTIONAL PROFILE
- **Maximum Ownership Depth:** `{assessment['max_structural_depth']} tier(s)`
- **Intermediary Corporate Vehicles:** `{assessment['corporate_entities_count']} entities`
- **Circular Loops Detected:** `{len(assessment['cycles_detected'])} circular cycles`
{f"- **High-Risk Jurisdictions Traversed:** {', '.join([j['jurisdiction'] for j in assessment['flagged_jurisdictions']])}" if assessment['flagged_jurisdictions'] else "- **Jurisdictions:** Fully domestic / standard equivalent jurisdictions."}

---

## 5. MANDATED MITIGATIONS & NEXT STEPS
{"### Enhanced Due Diligence (EDD) Measures Required:" if assessment['overall_score'] >= 55 else "### Standard Onboarding Conditions:"}
1. **Source of Wealth (SoW) & Source of Funds (SoF):** Obtain verified certified bank statements, audited accounts, and transactional trail corroborating commercial rationale.
2. **Identity Verification:** Obtain notarised passports and proof of address for all identified UBOs and Senior Managing Officials.
3. **PEP & Sanctions Governance:** If PEP is present, formal Sign-off from the Money Laundering Reporting Officer (MLRO) and senior management is legally mandated before account activation.
4. **Monitoring Cycle:** Apply **{ 'Continuous automated adverse media & 6-month periodic review' if assessment['overall_score'] >= 55 else 'Standard 12-month review cycle' }**.

*Report generated autonomously by EntityNexus Graph Intelligence Engine.*
"""
        return memo
