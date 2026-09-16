from typing import List, Dict, Any, Tuple
import networkx as nx

def assess_ofsi_aggregate_sanctions(graph_data: Dict[str, Any], raw_data: Dict[str, Any], assessment_ubos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    UK OFSI 50% Aggregate Ownership & Control Assessment:
    Under the UK Sanctions and Anti-Money Laundering Act 2018 (SAMLA 2018) & OFSI General Guidance Chapter 4:
    1. Aggregate Ownership Test:
       - Sum direct and indirect shareholdings held collectively by all designated (sanctioned) persons.
       - If aggregate_sanctioned_percentage > 50.0%:
         Status: ASSET_FREEZE_SUBJECT (Aggregated Majority Ownership >50%)
    2. Control Test (De Facto Control without Majority Equity):
       - If any designated person holds rights to appoint/remove majority of the board or
         exercises dominant influence / golden shares / de facto management control regardless of equity %.
         Status: ASSET_FREEZE_SUBJECT (De Facto Control / Board Dominance)
    """
    target_id = raw_data.get("company_id", "")
    target_name = raw_data.get("company_name", "Target Entity")

    # Rebuild graph to trace direct and indirect paths from all entities to target
    G = nx.DiGraph()
    entities_map = {}
    for e in raw_data.get("entities", []):
        entities_map[e["id"]] = e
        G.add_node(e["id"], **e)

    for r in raw_data.get("relationships", []):
        G.add_edge(
            r["source"],
            r["target"],
            ownership_pct=float(r.get("ownership_pct", 0.0)),
            nature_of_control=r.get("nature_of_control", "")
        )

    # 1. Identify all sanctioned entities and natural persons in the network
    sanctioned_nodes = []
    for node_id, data in G.nodes(data=True):
        if data.get("sanction_status", False):
            sanctioned_nodes.append((node_id, data))

    # Also check if any UBO assessment object is flagged as sanctioned
    for u in assessment_ubos:
        if u.get("sanction_status", False):
            uid = u.get("id")
            if uid and uid not in [n[0] for n in sanctioned_nodes]:
                sanctioned_nodes.append((uid, u))

    sanctioned_parties_involved = []
    total_aggregate_equity = 0.0
    has_de_facto_control = False
    control_evidence = []

    for s_id, s_attr in sanctioned_nodes:
        s_name = s_attr.get("name", s_id)
        effective_pct = 0.0

        # Calculate effective equity into target
        if s_id == target_id:
            effective_pct = 100.0
        else:
            try:
                paths = list(nx.all_simple_paths(G, source=s_id, target=target_id, cutoff=8))
            except Exception:
                paths = []

            for path in paths:
                prod = 1.0
                for i in range(len(path) - 1):
                    prod *= G[path[i]][path[i + 1]].get("ownership_pct", 0.0)
                effective_pct += prod * 100.0

        # Check de facto control or dominance indicators
        role = str(s_attr.get("role", "")).lower()
        advisory = str(s_attr.get("sanction_advisory", "")).lower()
        details = str(s_attr.get("pep_details", "")).lower()

        # Edge control check
        edge_controls = []
        if G.has_node(s_id):
            for succ in G.successors(s_id):
                ctrl = str(G[s_id][succ].get("nature_of_control", "")).lower()
                if any(c in ctrl for c in ["appoint", "remove", "majority of board", "dominant", "golden share", "de facto", "negative control"]):
                    has_de_facto_control = True
                    control_evidence.append(f"Designated person '{s_name}' exercises board control: {G[s_id][succ].get('nature_of_control')}")

        if any(c in role or c in advisory or c in details for c in ["majority board", "appoint", "remove", "dominant influence", "de facto controller", "golden share"]):
            has_de_facto_control = True
            control_evidence.append(f"Designated person '{s_name}' holds dominance: {s_attr.get('role')}")

        total_aggregate_equity += effective_pct

        sanctioned_parties_involved.append({
            "party_id": s_id,
            "party_name": s_name,
            "is_individual": s_attr.get("is_individual", False),
            "jurisdiction": s_attr.get("jurisdiction", "Unknown"),
            "effective_ownership_pct": round(effective_pct, 2),
            "sanction_advisory": s_attr.get("sanction_advisory", "Designated under international sanctions regimes."),
            "role": s_attr.get("role", "Shareholder/Controller")
        })

    total_aggregate_equity = round(total_aggregate_equity, 2)
    is_blocked = False
    blocking_status = "CLEAR"
    blocking_reasons = []

    if total_aggregate_equity > 50.0:
        is_blocked = True
        blocking_status = "ASSET_FREEZE_SUBJECT (Aggregated Majority Ownership >50%)"
        blocking_reasons.append(
            f"Aggregate designated equity ownership is {total_aggregate_equity}%, exceeding the statutory 50% threshold under UK SAMLA 2018."
        )

    if has_de_facto_control:
        is_blocked = True
        if blocking_status == "CLEAR":
            blocking_status = "ASSET_FREEZE_SUBJECT (De Facto Control / Board Dominance)"
        else:
            blocking_status = "ASSET_FREEZE_SUBJECT (Majority Ownership & De Facto Control)"
        blocking_reasons.extend(control_evidence)

    if not is_blocked and len(sanctioned_parties_involved) > 0:
        blocking_status = "MINORITY_SANCTIONED_EXPOSURE"
        blocking_reasons.append(
            f"Minority designated interest identified ({total_aggregate_equity}% <= 50%). Entity is not automatically blocked under aggregate test, but funds remittances to designated persons are strictly prohibited."
        )

    return {
        "is_blocked_entity": is_blocked,
        "aggregate_sanctioned_equity": total_aggregate_equity,
        "blocking_status": blocking_status,
        "blocking_reasons": blocking_reasons,
        "sanctioned_parties_count": len(sanctioned_parties_involved),
        "sanctioned_parties_involved": sanctioned_parties_involved,
        "regulatory_reference": "UK Sanctions and Anti-Money Laundering Act 2018 (SAMLA) / OFSI General Guidance Chapter 4 (Ownership and Control)",
        "statutory_prohibition": "Sections 11 & 12 of SAMLA 2018: Absolute prohibition on dealing with funds or economic resources owned, held or controlled directly or indirectly by designated persons without an official OFSI specific licence." if is_blocked else "Standard compliance screening."
    }
