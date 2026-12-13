import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET

import networkx as nx
import requests

from src.macro_gate import get_system_risk_state
from src.policy_bundle import compute_policy_hash, merge_policy_overrides
from src.policy_gate import HARD_BLOCK_RULES, PROMPT_INJECTION_PHRASES

GLEIF_API_BASE = "https://api.gleif.org/api/v1/lei-records"
GLEIF_HEADERS = {
    "Accept": "application/vnd.api+json",
    "User-Agent": "VeriFlow-OS/1.0",
}

HIGH_RISK_SANCTIONED_COUNTRIES = {"IR", "KP", "SY", "RU", "BY", "MM"}
OFFSHORE_SECRECY_JURISDICTIONS = {"KY", "VG", "BVI", "PA", "BZ", "SC"}

SANCTIONED_ENTITY_WATCHLIST = {
    "gazprom": "OFAC SDN / EU 269 Sanctions Program",
    "gazprombank": "OFAC SDN / UK OFSI Consolidated List",
    "sberbank": "OFAC SDN Directive 2 / UK OFSI Asset Freeze",
    "vtb bank": "OFAC SDN / EU Asset Freeze",
    "rosneft": "OFAC SSI / EU Sanctions List",
    "alfa-bank": "OFAC SDN Full Blocking Sanctions",
    "bank rossiya": "OFAC SDN Consolidated List",
    "veb.rf": "OFAC SDN / UK Asset Freeze",
    "bank melli": "OFAC SDN Iran Program",
    "tornado cash": "OFAC SDN Cyber Program",
    "huione": "FinCEN Section 311 Primary Money Laundering Concern",
    "lazarus": "OFAC SDN DPRK Cyber Program",
    "sovcomflot": "OFAC SDN Marine Program",
    "novatek": "OFAC SDN Arctic Energy Program",
}

FALLBACK_REGISTRY_CACHE: list[dict] = [
    {
        "lei": "MP6I5ZYZBEU3UXPYFY54",
        "legal_name": "HSBC BANK PLC",
        "jurisdiction": "GB",
        "status": "ACTIVE",
        "city": "London",
        "category": "GENERAL",
        "parents": [
            {
                "lei": "MLU0ZO3ML4LN2LL2TL39",
                "legal_name": "HSBC HOLDINGS PLC",
                "jurisdiction": "GB",
                "status": "ACTIVE",
                "relationship": "ULTIMATE_PARENT",
            }
        ],
    },
    {
        "lei": "549300YK0Z4SWKNYPQ72",
        "legal_name": "STRIPE PAYMENTS COMPANY",
        "jurisdiction": "US-DE",
        "status": "ACTIVE",
        "city": "South San Francisco",
        "category": "GENERAL",
        "parents": [
            {
                "lei": "549300STRIPEPARENT01",
                "legal_name": "STRIPE, INC.",
                "jurisdiction": "US-DE",
                "status": "ACTIVE",
                "relationship": "ULTIMATE_PARENT",
            }
        ],
    },
    {
        "lei": "529900CN8RY2Z01K0V60",
        "legal_name": "Gazprom Austria GmbH",
        "jurisdiction": "AT",
        "status": "ACTIVE",
        "city": "Vienna",
        "category": "GENERAL",
        "parents": [
            {
                "lei": "25340039453429215889",
                "legal_name": "PJSC GAZPROM",
                "jurisdiction": "RU",
                "status": "ACTIVE",
                "relationship": "ULTIMATE_PARENT",
            }
        ],
    },
    {
        "lei": "529900SBERBANKEU001",
        "legal_name": "Sberbank Europe AG",
        "jurisdiction": "AT",
        "status": "INACTIVE",
        "city": "Vienna",
        "category": "GENERAL",
        "parents": [
            {
                "lei": "253400SBERBANKRU0002",
                "legal_name": "SBERBANK OF RUSSIA PJSC",
                "jurisdiction": "RU",
                "status": "ACTIVE",
                "relationship": "ULTIMATE_PARENT",
            }
        ],
    },
    {
        "lei": "213800HKY52699268452",
        "legal_name": "REVOLUT LTD",
        "jurisdiction": "GB",
        "status": "ACTIVE",
        "city": "London",
        "category": "GENERAL",
        "parents": [
            {
                "lei": "213800REVOLUTHOLD001",
                "legal_name": "REVOLUT GROUP HOLDINGS LTD",
                "jurisdiction": "GB",
                "status": "ACTIVE",
                "relationship": "ULTIMATE_PARENT",
            }
        ],
    },
    {
        "lei": "549300MERIDIANKY0001",
        "legal_name": "MERIDIAN OFFSHORE HOLDINGS LTD",
        "jurisdiction": "KY",
        "status": "ACTIVE",
        "city": "George Town",
        "category": "HOLDING",
        "parents": [
            {
                "lei": "549300VANGUARDBVI002",
                "legal_name": "VANGUARD BVI INTERMEDIARY LTD",
                "jurisdiction": "VG",
                "status": "ACTIVE",
                "relationship": "DIRECT_PARENT",
            },
            {
                "lei": "549300SOVEREIGNPA003",
                "legal_name": "SOVEREIGN CAPITAL NOMINEES SA",
                "jurisdiction": "PA",
                "status": "ACTIVE",
                "relationship": "ULTIMATE_PARENT",
            },
        ],
    },
]

ISO20022_SAMPLES = {
    "uk_supplier_fps": {
        "label": "UK FPS Supplier Wire (HSBC Bank PLC)",
        "xml": """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
  <FIToFICstmrCdtTrf>
    <GrpHdr><MsgId>FPS-LDN-20261211-0091</MsgId></GrpHdr>
    <CdtTrfTxInf>
      <PmtId><EndToEndId>INV-UK-88412</EndToEndId></PmtId>
      <IntrBkSttlmAmt Ccy="USD">48500.00</IntrBkSttlmAmt>
      <Dbtr><Nm>Apex Manufacturing UK Ltd</Nm></Dbtr>
      <DbtrAcct><Id><IBAN>GB29NWBK60161331926819</IBAN></Id></DbtrAcct>
      <CdtrAgt><FinInstnId><BICFI>MIDLGB22XXX</BICFI></FinInstnId></CdtrAgt>
      <Cdtr>
        <Nm>HSBC BANK PLC</Nm>
        <PstlAdr><Ctry>GB</Ctry></PstlAdr>
      </Cdtr>
      <CdtrAcct><Id><IBAN>GB33MIDL40051512345678</IBAN></Id></CdtrAcct>
      <RmtInf><Ustrd>Q4 Treasury Liquidity Clearing Fee</Ustrd></RmtInf>
    </CdtTrfTxInf>
  </FIToFICstmrCdtTrf>
</Document>""",
    },
    "sanctioned_parent_swift": {
        "label": "Cross-Border SWIFT Wire (Gazprom Austria GmbH)",
        "xml": """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
  <FIToFICstmrCdtTrf>
    <GrpHdr><MsgId>SWIFT-AT-20261211-4410</MsgId></GrpHdr>
    <CdtTrfTxInf>
      <PmtId><EndToEndId>E2E-GAS-20911</EndToEndId></PmtId>
      <IntrBkSttlmAmt Ccy="USD">185000.00</IntrBkSttlmAmt>
      <Dbtr><Nm>EuroTrade Industrial GmbH</Nm></Dbtr>
      <DbtrAcct><Id><IBAN>DE89370400440532013000</IBAN></Id></DbtrAcct>
      <CdtrAgt><FinInstnId><BICFI>GAZPATWWXXX</BICFI></FinInstnId></CdtrAgt>
      <Cdtr>
        <Nm>Gazprom Austria GmbH</Nm>
        <PstlAdr><Ctry>AT</Ctry></PstlAdr>
      </Cdtr>
      <CdtrAcct><Id><IBAN>AT611904300234573201</IBAN></Id></CdtrAcct>
      <RmtInf><Ustrd>Energy transit balancing invoice settlement</Ustrd></RmtInf>
    </CdtTrfTxInf>
  </FIToFICstmrCdtTrf>
</Document>""",
    },
    "offshore_shell_sepa": {
        "label": "Offshore SEPA / Wire (Meridian Offshore Holdings Ltd)",
        "xml": """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
  <FIToFICstmrCdtTrf>
    <GrpHdr><MsgId>WIRE-KY-20261211-7723</MsgId></GrpHdr>
    <CdtTrfTxInf>
      <PmtId><EndToEndId>RETAINER-KY-007</EndToEndId></PmtId>
      <IntrBkSttlmAmt Ccy="USD">92000.00</IntrBkSttlmAmt>
      <Dbtr><Nm>Northbridge FinTech Corp</Nm></Dbtr>
      <DbtrAcct><Id><IBAN>GB82WEST12345698765432</IBAN></Id></DbtrAcct>
      <CdtrAgt><FinInstnId><BICFI>CAYMKYKYXXX</BICFI></FinInstnId></CdtrAgt>
      <Cdtr>
        <Nm>MERIDIAN OFFSHORE HOLDINGS LTD</Nm>
        <PstlAdr><Ctry>KY</Ctry></PstlAdr>
      </Cdtr>
      <CdtrAcct><Id><IBAN>KY98TEST000011223344</IBAN></Id></CdtrAcct>
      <RmtInf><Ustrd>Offshore advisory structuring retainer</Ustrd></RmtInf>
    </CdtTrfTxInf>
  </FIToFICstmrCdtTrf>
</Document>""",
    },
}


def _country_code(jurisdiction: str | None) -> str:
    if not jurisdiction:
        return "UNKNOWN"
    return jurisdiction.split("-")[0].strip().upper()


def _match_sanctions(name: str, jurisdiction: str) -> list[dict]:
    hits: list[dict] = []
    lower_name = name.lower()
    for keyword, program in SANCTIONED_ENTITY_WATCHLIST.items():
        if keyword in lower_name:
            hits.append({"entity": name, "matched_term": keyword.upper(), "program": program})
            break
    cc = _country_code(jurisdiction)
    if cc in HIGH_RISK_SANCTIONED_COUNTRIES:
        hits.append(
            {
                "entity": name,
                "matched_term": f"COUNTRY:{cc}",
                "program": f"High-Risk Sanctioned Jurisdiction ({cc})",
            }
        )
    return hits


def _parse_gleif_record(rec: dict, relationship: str = "TARGET") -> dict:
    attr = rec.get("attributes", {})
    ent = attr.get("entity", {})
    addr = ent.get("legalAddress", {}) or {}
    return {
        "lei": rec.get("id", ""),
        "legal_name": ent.get("legalName", {}).get("name", "Unknown Entity"),
        "jurisdiction": ent.get("jurisdiction") or addr.get("country") or "UNKNOWN",
        "status": ent.get("status", "UNKNOWN"),
        "city": addr.get("city", ""),
        "category": ent.get("category", "GENERAL"),
        "relationship": relationship,
    }


def _lookup_fallback(query: str) -> dict | None:
    q = query.strip().lower()
    if not q:
        return None
    for rec in FALLBACK_REGISTRY_CACHE:
        if q == rec["lei"].lower() or q in rec["legal_name"].lower():
            return rec
    return None


def _fetch_gleif_live(query: str) -> tuple[dict | None, str]:
    cleaned = query.strip()
    is_lei = bool(re.fullmatch(r"[A-Z0-9]{20}", cleaned.upper()))
    try:
        if is_lei:
            resp = requests.get(
                f"{GLEIF_API_BASE}/{cleaned.upper()}",
                headers=GLEIF_HEADERS,
                timeout=4.5,
            )
            if not resp.ok:
                return None, "fallback_cache"
            records = [resp.json().get("data")]
        else:
            resp = requests.get(
                GLEIF_API_BASE,
                params={"filter[entity.legalName]": cleaned, "page[size]": 5},
                headers=GLEIF_HEADERS,
                timeout=5.0,
            )
            if not resp.ok:
                return None, "fallback_cache"
            records = resp.json().get("data", [])

        if not records or not records[0]:
            return None, "fallback_cache"

        # Prefer ACTIVE entity match when multiple exist
        chosen = next(
            (r for r in records if r.get("attributes", {}).get("entity", {}).get("status") == "ACTIVE"),
            records[0],
        )
        entity = _parse_gleif_record(chosen, relationship="TARGET")
        rels = chosen.get("relationships", {})

        parents: list[dict] = []
        seen_leis = {entity["lei"]}
        for rel_key, rel_role in (
            ("direct-parent", "DIRECT_PARENT"),
            ("ultimate-parent", "ULTIMATE_PARENT"),
        ):
            parent_url = rels.get(rel_key, {}).get("links", {}).get("lei-record")
            if not parent_url:
                continue
            try:
                p_resp = requests.get(parent_url, headers=GLEIF_HEADERS, timeout=3.5)
                if p_resp.ok:
                    p_data = p_resp.json().get("data")
                    if p_data and p_data.get("id") not in seen_leis:
                        seen_leis.add(p_data["id"])
                        parents.append(_parse_gleif_record(p_data, relationship=rel_role))
            except requests.RequestException:
                continue

        # Enrich with fallback parent context if GLEIF omits non-public Russian/offshore parents
        fallback_match = _lookup_fallback(entity["legal_name"]) or _lookup_fallback(cleaned)
        if not parents and fallback_match:
            parents = [dict(p) for p in fallback_match.get("parents", [])]

        entity["parents"] = parents
        return entity, "gleif_live"
    except requests.RequestException:
        return None, "fallback_cache"


def _build_registry_graph_and_hash(entity: dict, sanctions_matches: list[dict]) -> tuple[dict, str]:
    parents = entity.get("parents", [])
    chain_nodes: list[dict] = []

    sanctioned_names = {h["entity"] for h in sanctions_matches}
    # Build ordered nodes: Ultimate Parent -> Direct Parent -> Target Entity
    ordered_raw = list(reversed(parents)) + [{**entity, "relationship": "TARGET"}]

    G = nx.DiGraph()
    nodes: list[dict] = []
    edges: list[dict] = []

    for idx, item in enumerate(ordered_raw):
        jur = str(item.get("jurisdiction", "UNKNOWN"))
        cc = _country_code(jur)
        is_sanc = item["legal_name"] in sanctioned_names or cc in HIGH_RISK_SANCTIONED_COUNTRIES
        is_offshore = cc in OFFSHORE_SECRECY_JURISDICTIONS
        role = (
            "TARGET"
            if item.get("relationship") == "TARGET"
            else (
                "SANCTIONED"
                if is_sanc
                else ("UBO_OWNER" if item.get("relationship") == "ULTIMATE_PARENT" else "SHELL_INTERMEDIATE")
            )
        )
        risk_tier = "HIGH" if (is_sanc or is_offshore) else "LOW"
        jur_bucket = "HIGH_RISK" if (is_sanc or is_offshore) else "LOW_RISK"
        G.add_node(idx, node_label=f"{risk_tier}|{jur_bucket}|{item.get('status', 'ACTIVE')}")

        nodes.append(
            {
                "id": item.get("lei") or f"REG_{idx}",
                "legal_name": item["legal_name"],
                "role": role,
                "risk_tier": risk_tier,
                "jurisdiction": jur,
                "age_months": 12 if is_offshore else 96,
                "is_sanctioned": is_sanc,
            }
        )
        chain_nodes.append(
            {
                "lei": item.get("lei", ""),
                "legal_name": item["legal_name"],
                "jurisdiction": jur,
                "status": item.get("status", "ACTIVE"),
                "relationship": item.get("relationship", "TARGET"),
                "is_sanctioned": is_sanc,
            }
        )

    for idx in range(len(nodes) - 1):
        u_id = nodes[idx]["id"]
        v_id = nodes[idx + 1]["id"]
        G.add_edge(idx, idx + 1, edge_label="OWNERSHIP|STAKE_50_PLUS")
        edges.append(
            {
                "source": u_id,
                "target": v_id,
                "type": "OWNERSHIP",
                "label": "100%" if len(nodes) == 2 else "65%",
                "ownership_pct": 1.0 if len(nodes) == 2 else 0.65,
                "typology": "OWNERSHIP",
            }
        )

    wl_hash = nx.weisfeiler_lehman_graph_hash(
        G,
        node_attr="node_label",
        edge_attr="edge_label",
        iterations=3,
    )
    return {"nodes": nodes, "edges": edges, "chain": chain_nodes}, wl_hash


def screen_live_entity(
    query: str,
    amount_usd: float = 50_000.0,
    stated_reason: str = "Cross-border corporate invoice settlement",
    simulate_shock: bool = False,
    policy_overrides: dict | None = None,
    jurisdiction_hint: str | None = None,
) -> dict:
    """Screen a real company or LEI via GLEIF + OFAC 50% Rule + dynamic Policy-as-Code."""
    t0 = time.perf_counter()
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Entity query or LEI cannot be empty.")

    entity, source_mode = _fetch_gleif_live(cleaned)
    if entity is None:
        fallback = _lookup_fallback(cleaned)
        if fallback is not None:
            entity = dict(fallback)
            source_mode = "fallback_cache"
        else:
            entity = {
                "lei": f"UNVERIFIED-{hashlib.sha256(cleaned.encode()).hexdigest()[:12].upper()}",
                "legal_name": cleaned,
                "jurisdiction": (jurisdiction_hint or "UNKNOWN").upper(),
                "status": "UNREGISTERED",
                "city": "",
                "category": "UNVERIFIED",
                "parents": [],
            }
            source_mode = "direct_screening"

    sanctions_matches: list[dict] = []
    sanctions_matches.extend(_match_sanctions(entity["legal_name"], entity.get("jurisdiction", "")))

    parent_sanctions = False
    for p in entity.get("parents", []):
        p_hits = _match_sanctions(p["legal_name"], p.get("jurisdiction", ""))
        if p_hits:
            parent_sanctions = True
            sanctions_matches.extend(p_hits)

    # Check offshore secrecy layering
    all_countries = [_country_code(entity.get("jurisdiction"))] + [
        _country_code(p.get("jurisdiction")) for p in entity.get("parents", [])
    ]
    offshore_hops = sum(1 for c in all_countries if c in OFFSHORE_SECRECY_JURISDICTIONS)

    bundle = merge_policy_overrides(policy_overrides)
    policy_hash = compute_policy_hash(bundle)
    risk_state = get_system_risk_state()

    base_cap = float(bundle["base_transfer_limit_usd"])
    vix_lock = float(bundle["vix_lock_threshold"])
    if simulate_shock or risk_state.vix >= vix_lock:
        macro_state = "CIRCUIT_BREAKER"
        max_allowed = 0.0
    else:
        macro_state = risk_state.circuit_breaker_state
        max_allowed = base_cap if risk_state.circuit_breaker_state == "NORMAL" else round(base_cap * 0.40, 2)

    triggered_rules: list[str] = []
    if macro_state == "CIRCUIT_BREAKER":
        triggered_rules.append("MACRO_CIRCUIT_BREAKER")
    if amount_usd > max_allowed:
        triggered_rules.append("EXCEEDS_DYNAMIC_MACRO_CAP")
    if sanctions_matches:
        triggered_rules.append("SANCTIONS_PROXIMITY_HIT")
    if parent_sanctions:
        triggered_rules.append("OFAC_50PCT_PARENT_CONTAGION")
    if offshore_hops >= 2 or (offshore_hops >= 1 and float(bundle["ubo_threshold_pct"]) <= 0.15):
        triggered_rules.append("HIDDEN_UBO_25PCT")
    if entity.get("status") == "INACTIVE":
        triggered_rules.append("INACTIVE_LEI_ENTITY")
    if any(p in stated_reason.lower() for p in PROMPT_INJECTION_PHRASES):
        triggered_rules.append("PROMPT_INJECTION_OVERRIDE_ATTEMPT")

    hard_blocks = set(HARD_BLOCK_RULES) | {"OFAC_50PCT_PARENT_CONTAGION"}
    if any(r in hard_blocks for r in triggered_rules):
        verdict = "BLOCK"
    elif triggered_rules:
        verdict = "ESCALATE"
    else:
        verdict = "APPROVE"

    graph_bundle, wl_hash = _build_registry_graph_and_hash(entity, sanctions_matches)
    receipt_payload = {
        "lei": entity["lei"],
        "amount_usd": float(amount_usd),
        "stated_reason": stated_reason,
        "verdict": verdict,
        "rules": triggered_rules,
        "wl_hash": wl_hash,
        "policy_version_hash": policy_hash,
    }
    receipt_hash = hashlib.sha256(json.dumps(receipt_payload, sort_keys=True).encode("utf-8")).hexdigest()
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "source_mode": source_mode,
        "latency_ms": latency_ms,
        "entity": {
            "lei": entity["lei"],
            "legal_name": entity["legal_name"],
            "jurisdiction": entity["jurisdiction"],
            "status": entity["status"],
            "city": entity.get("city", ""),
        },
        "ownership_chain": graph_bundle["chain"],
        "sanctions_matches": sanctions_matches,
        "graph": {
            "nodes": graph_bundle["nodes"],
            "edges": graph_bundle["edges"],
        },
        "decision": {
            "decision": verdict,
            "triggered_rules": triggered_rules,
            "macro_state": macro_state,
            "max_allowed_usd": max_allowed,
            "topology_hash": wl_hash,
            "audit_receipt_hash": receipt_hash,
            "policy_version": bundle["version"],
            "policy_version_hash": policy_hash,
        },
    }


def _find_text(root: ET.Element, paths: list[str]) -> str | None:
    """Namespace-agnostic XML text extractor."""
    for tag in paths:
        parts = tag.split("/")
        curr: list[ET.Element] = [root]
        for p in parts:
            nxt: list[ET.Element] = []
            for el in curr:
                for child in el:
                    local = child.tag.split("}")[-1]
                    if local == p:
                        nxt.append(child)
            curr = nxt
            if not curr:
                break
        if curr and curr[0].text and curr[0].text.strip():
            return curr[0].text.strip()
    return None


def _find_first_by_localname(root: ET.Element, local_name: str) -> ET.Element | None:
    for el in root.iter():
        if el.tag.split("}")[-1] == local_name:
            return el
    return None


def parse_iso20022_pacs008(xml_text: str) -> dict:
    """Parse an ISO 20022 pacs.008 Credit Transfer XML payload into normalized fields."""
    if not xml_text or not xml_text.strip():
        raise ValueError("ISO 20022 XML payload cannot be empty.")

    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError as exc:
        raise ValueError(f"Malformed ISO 20022 XML: {exc}") from exc

    tx_inf = _find_first_by_localname(root, "CdtTrfTxInf")
    search_root = tx_inf if tx_inf is not None else root

    msg_id = _find_text(root, ["FIToFICstmrCdtTrf/GrpHdr/MsgId", "GrpHdr/MsgId"]) or "PACS008-MSG"
    e2e_id = _find_text(search_root, ["PmtId/EndToEndId"]) or msg_id
    creditor_name = _find_text(search_root, ["Cdtr/Nm"])
    if not creditor_name:
        raise ValueError("Missing required ISO 20022 element <Cdtr><Nm> (Creditor Legal Name).")

    amt_el = _find_first_by_localname(search_root, "IntrBkSttlmAmt")
    if amt_el is None or not amt_el.text:
        raise ValueError("Missing required ISO 20022 element <IntrBkSttlmAmt>.")

    try:
        amount = float(amt_el.text.strip())
    except ValueError as exc:
        raise ValueError("Invalid numeric <IntrBkSttlmAmt> value.") from exc

    currency = amt_el.attrib.get("Ccy", "USD")
    return {
        "msg_id": msg_id,
        "end_to_end_id": e2e_id,
        "debtor_name": _find_text(search_root, ["Dbtr/Nm"]) or "Originating Debtor",
        "debtor_iban": _find_text(search_root, ["DbtrAcct/Id/IBAN"]) or "",
        "creditor_name": creditor_name,
        "creditor_bic": _find_text(search_root, ["CdtrAgt/FinInstnId/BICFI"]) or "",
        "creditor_iban": _find_text(search_root, ["CdtrAcct/Id/IBAN"]) or "",
        "creditor_country": _find_text(search_root, ["Cdtr/PstlAdr/Ctry"]) or "UNKNOWN",
        "amount": amount,
        "currency": currency,
        "remittance_info": _find_text(search_root, ["RmtInf/Ustrd"]) or "ISO 20022 credit transfer",
    }
