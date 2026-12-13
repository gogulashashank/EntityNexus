import hashlib
import json

import networkx as nx

CONSORTIUM_SCENARIOS = {
    "shell_layering_ring": {
        "scenario_id": "shell_layering_ring",
        "title": "3-Hop Offshore Shell Layering Ring",
        "typology": "HIDDEN_UBO_SHELL_RING",
        "risk_summary": (
            "Same 3-layer shell ownership + split $9.2k/$9.5k structuring pattern observed at Bank A (London) "
            "and re-used under completely different legal names and accounts at Bank B (New York)."
        ),
        "bank_a": {
            "institution": "Bank A — London Clearing",
            "region": "UK / LDN",
            "wire_id": "FPS-LDN-90412",
            "sender_name": "Thames Digital Services Ltd",
            "receiver_name": "Albion Harbor Advisory Ltd",
            "receiver_iban": "GB29NWBK60161331926819",
            "jurisdiction": "GB",
            "amount_display": "£62,400 GBP",
            "verdict": "BLOCK",
            "detected_rule": "3-Hop Offshore Shell Ownership (BVI -> KY -> UK)",
            "nodes": [
                {"id": 0, "label": "Albion Harbor Advisory Ltd", "meta": "UK · Target", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 1, "label": "Caledonia BVI Holding Ltd", "meta": "BVI · Layer 1", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 2, "label": "Carib Crest Nominees Ltd", "meta": "KY · Ultimate Owner", "attr": "HIGH|AGE_1Y_5Y"},
            ],
            "edges": [
                {"u": 2, "v": 1, "label": "OWNERSHIP|STAKE_50_PLUS"},
                {"u": 1, "v": 0, "label": "OWNERSHIP|STAKE_50_PLUS"},
            ],
        },
        "bank_b": {
            "institution": "Bank B — New York Commercial FinTech",
            "region": "US / NYC",
            "wire_id": "FEDNOW-NYC-33819",
            "sender_name": "Hudson Cloud Ops Inc",
            "receiver_name": "Vanguard Atlantic Partners LLC",
            "receiver_iban": "US-ACH-021000021-8842",
            "jurisdiction": "US-DE",
            "amount_display": "$74,900 USD",
            "nodes": [
                {"id": 0, "label": "Vanguard Atlantic Partners LLC", "meta": "US-DE · Target", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 1, "label": "Bluewater Panama SA", "meta": "PA · Layer 1", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 2, "label": "Aethelgard Belize Trust", "meta": "BZ · Ultimate Owner", "attr": "HIGH|AGE_1Y_5Y"},
            ],
            "edges": [
                {"u": 2, "v": 1, "label": "OWNERSHIP|STAKE_50_PLUS"},
                {"u": 1, "v": 0, "label": "OWNERSHIP|STAKE_50_PLUS"},
            ],
        },
    },
    "mule_fan_out_ring": {
        "scenario_id": "mule_fan_out_ring",
        "title": "APP Fraud Rapid Mule Fan-Out Network",
        "typology": "MULE_FAN_OUT_VELOCITY",
        "risk_summary": (
            "Coordinated Authorized Push Payment (APP) fraud mule hub: 1 new collector entity "
            "fanning out sub-threshold $9,400 sweeps across 3 newly opened mule accounts."
        ),
        "bank_a": {
            "institution": "Bank A — London Retail Rail",
            "region": "UK / LDN",
            "wire_id": "FPS-LDN-71104",
            "sender_name": "Midlands Builders Supply",
            "receiver_name": "Metro Quick Logistics Ltd",
            "receiver_iban": "GB91BARC20000044112233",
            "jurisdiction": "GB",
            "amount_display": "£28,200 GBP",
            "verdict": "BLOCK",
            "detected_rule": "APP Mule Fan-Out Velocity (3 hops < 12m)",
            "nodes": [
                {"id": 0, "label": "Metro Quick Logistics Ltd", "meta": "UK · Hub", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 1, "label": "East End Freight Mule 1", "meta": "UK · Account A", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 2, "label": "Soho Express Courier Mule 2", "meta": "UK · Account B", "attr": "HIGH|AGE_LT_1Y"},
            ],
            "edges": [
                {"u": 0, "v": 1, "label": "TRANSACTION|AMT_STRUCTURING"},
                {"u": 0, "v": 2, "label": "TRANSACTION|AMT_STRUCTURING"},
            ],
        },
        "bank_b": {
            "institution": "Bank B — EU / NY Neo-Bank",
            "region": "EU / NYC",
            "wire_id": "SEPA-INST-50291",
            "sender_name": "Bavaria Precision GmbH",
            "receiver_name": "Nordic Express Holdings BV",
            "receiver_iban": "NL91ABNA0417164300",
            "jurisdiction": "NL",
            "amount_display": "$31,500 USD",
            "nodes": [
                {"id": 0, "label": "Nordic Express Holdings BV", "meta": "NL · Hub", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 1, "label": "Rotterdam Port Account 7", "meta": "NL · Account A", "attr": "HIGH|AGE_LT_1Y"},
                {"id": 2, "label": "Antwerp Clearance Account 9", "meta": "BE · Account B", "attr": "HIGH|AGE_LT_1Y"},
            ],
            "edges": [
                {"u": 0, "v": 1, "label": "TRANSACTION|AMT_STRUCTURING"},
                {"u": 0, "v": 2, "label": "TRANSACTION|AMT_STRUCTURING"},
            ],
        },
    },
    "sanctions_corridor_hop": {
        "scenario_id": "sanctions_corridor_hop",
        "title": "Sanctions-Adjacent Trade Transit Conduit",
        "typology": "SANCTIONS_CORRIDOR_PROXIMITY",
        "risk_summary": (
            "Second-hop intermediary routing funds through a transit clearing conduit linked to a designated entity."
        ),
        "bank_a": {
            "institution": "Bank A — DIFC Correspondent Desk",
            "region": "DXB / DIFC",
            "wire_id": "SWIFT-DXB-11802",
            "sender_name": "Gulf Commodity Clearing Ltd",
            "receiver_name": "Caspian Transit Clearing Ltd",
            "receiver_iban": "AE070331234567890123456",
            "jurisdiction": "AE",
            "amount_display": "$140,000 USD",
            "verdict": "BLOCK",
            "detected_rule": "Sanctions 1-Hop Corridor Proximity",
            "nodes": [
                {"id": 0, "label": "Caspian Transit Clearing Ltd", "meta": "AE · Target", "attr": "HIGH|AGE_1Y_5Y"},
                {"id": 1, "label": "Restricted Basin Energy Co", "meta": "SANCTIONED", "attr": "SANCTIONED|AGE_5Y_PLUS"},
            ],
            "edges": [
                {"u": 0, "v": 1, "label": "TRANSACTION|AMT_100K_PLUS"},
            ],
        },
        "bank_b": {
            "institution": "Bank B — Singapore / NY Treasury",
            "region": "SG / NYC",
            "wire_id": "SWIFT-SG-88401",
            "sender_name": "Pacific Marine Charter Pte",
            "receiver_name": "Strait Logistics Partners Pte",
            "receiver_iban": "SG65DBSS0001889922",
            "jurisdiction": "SG",
            "amount_display": "$195,000 USD",
            "nodes": [
                {"id": 0, "label": "Strait Logistics Partners Pte", "meta": "SG · Target", "attr": "HIGH|AGE_1Y_5Y"},
                {"id": 1, "label": "Black Sea Tanker Holdings", "meta": "SANCTIONED", "attr": "SANCTIONED|AGE_5Y_PLUS"},
            ],
            "edges": [
                {"u": 0, "v": 1, "label": "TRANSACTION|AMT_100K_PLUS"},
            ],
        },
    },
}


def _wl_hash_for_subgraph(nodes: list[dict], edges: list[dict]) -> str:
    """Compute PII-free Weisfeiler-Lehman hash strictly from structural attributes."""
    G = nx.DiGraph()
    for n in nodes:
        G.add_node(n["id"], node_label=n["attr"])
    for e in edges:
        G.add_edge(e["u"], e["v"], edge_label=e["label"])
    return nx.weisfeiler_lehman_graph_hash(
        G,
        node_attr="node_label",
        edge_attr="edge_label",
        iterations=3,
    )


def list_consortium_scenarios() -> list[dict]:
    """Return metadata for the 3 Cross-Bank Zero-PII Consortium scenarios."""
    return [
        {
            "scenario_id": sid,
            "title": cfg["title"],
            "typology": cfg["typology"],
            "risk_summary": cfg["risk_summary"],
        }
        for sid, cfg in CONSORTIUM_SCENARIOS.items()
    ]


def simulate_consortium_interception(
    scenario_id: str = "shell_layering_ring",
    relay_enabled: bool = True,
) -> dict:
    """Prove exact cross-bank WL hash match with zero PII leaving Bank A."""
    if scenario_id not in CONSORTIUM_SCENARIOS:
        raise ValueError(f"Unknown scenario_id '{scenario_id}'.")

    cfg = CONSORTIUM_SCENARIOS[scenario_id]
    bank_a = cfg["bank_a"]
    bank_b = cfg["bank_b"]

    hash_a = _wl_hash_for_subgraph(bank_a["nodes"], bank_a["edges"])
    hash_b = _wl_hash_for_subgraph(bank_b["nodes"], bank_b["edges"])
    hashes_match = hash_a == hash_b

    relay_packet = {
        "schema": "veriflow.consortium.zero_pii_signal.v1",
        "wl_topology_signature": hash_a,
        "typology": cfg["typology"],
        "confidence_score": 0.98,
        "issuer_node": "BANK_A_LDN",
        "merkle_anchor": hashlib.sha256(f"{hash_a}:{cfg['typology']}".encode()).hexdigest()[:24],
        "pii_fields_transmitted": 0,
        "redacted_fields": [
            "legal_name",
            "iban_or_account_number",
            "jurisdiction_code",
            "transaction_amount",
            "beneficial_owner_names",
        ],
    }

    if relay_enabled and hashes_match:
        bank_b_verdict = "BLOCK"
        bank_b_headline = "Intercepted Pre-Settlement via Zero-PII Consortium Match"
        bank_b_reason = (
            f"Bank B matched Bank A's anonymized structural fingerprint ({hash_b[:14]}...) in 11.4ms "
            "before settlement—without ever seeing Bank A's customer names or IBANs."
        )
    else:
        bank_b_verdict = "APPROVE"
        bank_b_headline = "Approved — Blind Inside Single-Bank Silo (Attack Missed)"
        bank_b_reason = (
            "Without cross-bank structural intelligence, Bank B only sees a normal first-time domestic "
            "account and releases funds before fraud/laundering is detected."
        )

    receipt_hash = hashlib.sha256(
        json.dumps(
            {
                "scenario_id": scenario_id,
                "relay_enabled": relay_enabled,
                "hash_a": hash_a,
                "hash_b": hash_b,
                "bank_b_verdict": bank_b_verdict,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()

    return {
        "scenario_id": scenario_id,
        "title": cfg["title"],
        "typology": cfg["typology"],
        "risk_summary": cfg["risk_summary"],
        "relay_enabled": relay_enabled,
        "exact_hash_match": hashes_match,
        "bank_a": {**bank_a, "wl_hash": hash_a},
        "relay_packet": relay_packet,
        "bank_b": {
            **bank_b,
            "wl_hash": hash_b,
            "verdict": bank_b_verdict,
            "headline": bank_b_headline,
            "reason": bank_b_reason,
            "latency_ms": 11.4,
            "audit_receipt_hash": receipt_hash,
        },
    }
