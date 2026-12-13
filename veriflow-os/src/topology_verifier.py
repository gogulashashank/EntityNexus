from collections import defaultdict, deque
from datetime import timedelta
from pathlib import Path

import duckdb
import networkx as nx
import pandas as pd

from src.ledger_generator import DB_PATH


def _age_bucket(age_months: int) -> str:
    if age_months < 12:
        return "AGE_LT_1Y"
    if age_months < 60:
        return "AGE_1Y_5Y"
    return "AGE_5Y_PLUS"


def _stake_bucket(pct: float) -> str:
    if pct >= 0.5:
        return "STAKE_50_PLUS"
    if pct >= 0.25:
        return "STAKE_25_50"
    return "STAKE_LT_25"


def _amount_bucket(amount_usd: float) -> str:
    if 8500.0 <= amount_usd <= 9900.0:
        return "AMT_STRUCTURING"
    if amount_usd >= 100_000.0:
        return "AMT_100K_PLUS"
    if amount_usd >= 10_000.0:
        return "AMT_10K_100K"
    return "AMT_LT_10K"


def _compute_24h_structuring_count(tx_df: pd.DataFrame, entity_id: str) -> int:
    """Count max transactions in [8500, 9900] involving entity_id inside any 24h window."""
    if tx_df.empty:
        return 0

    mask = (
        ((tx_df["sender_id"] == entity_id) | (tx_df["receiver_id"] == entity_id))
        & (tx_df["amount_usd"] >= 8500.0)
        & (tx_df["amount_usd"] <= 9900.0)
    )
    timestamps = pd.to_datetime(tx_df.loc[mask, "timestamp"]).sort_values().tolist()
    if not timestamps:
        return 0

    max_count = 0
    left = 0
    window = timedelta(hours=24)
    for right, ts in enumerate(timestamps):
        while ts - timestamps[left] > window:
            left += 1
        max_count = max(max_count, right - left + 1)
    return int(max_count)


def verify_counterparty_topology(entity_id: str, db_path: Path = DB_PATH) -> dict:
    """Analyze 2-hop graph fingerprint, upstream UBO stakes, sanctions exposure, and structuring."""
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        entities_df = conn.execute(
            """
            SELECT entity_id, risk_tier, age_months, is_sanctioned
            FROM entities
            """
        ).fetchdf()
        ownership_df = conn.execute(
            """
            SELECT parent_id, child_id, ownership_pct
            FROM ownership_edges
            """
        ).fetchdf()
        recent_tx_df = conn.execute(
            """
            WITH max_ts AS (SELECT MAX(timestamp) AS max_t FROM transactions)
            SELECT timestamp, sender_id, receiver_id, amount_usd
            FROM transactions, max_ts
            WHERE timestamp >= max_ts.max_t - INTERVAL 30 DAY
            """
        ).fetchdf()
    finally:
        conn.close()

    entity_lookup = entities_df.set_index("entity_id").to_dict(orient="index")
    if entity_id not in entity_lookup:
        raise ValueError(f"Entity '{entity_id}' not found in ledger.")

    # Build undirected 2-hop neighborhood across ownership and recent transactions
    undirected_adj: dict[str, set[str]] = defaultdict(set)
    for row in ownership_df.itertuples(index=False):
        undirected_adj[row.parent_id].add(row.child_id)
        undirected_adj[row.child_id].add(row.parent_id)
    for row in recent_tx_df.itertuples(index=False):
        undirected_adj[row.sender_id].add(row.receiver_id)
        undirected_adj[row.receiver_id].add(row.sender_id)

    hop_dist: dict[str, int] = {entity_id: 0}
    queue: deque[str] = deque([entity_id])
    while queue:
        curr = queue.popleft()
        if hop_dist[curr] >= 2:
            continue
        for nbr in undirected_adj.get(curr, ()):
            if nbr not in hop_dist:
                hop_dist[nbr] = hop_dist[curr] + 1
                queue.append(nbr)

    neighborhood = sorted(hop_dist.keys())
    node_idx_map = {eid: idx for idx, eid in enumerate(neighborhood)}

    # Build anonymized directed graph with ZERO PII (no legal_name, no entity_id)
    G = nx.DiGraph()
    for eid in neighborhood:
        meta = entity_lookup[eid]
        risk_tier = str(meta["risk_tier"])
        age_bucket = _age_bucket(int(meta["age_months"]))
        G.add_node(
            node_idx_map[eid],
            risk_tier=risk_tier,
            age_bucket=age_bucket,
            node_label=f"{risk_tier}|{age_bucket}",
        )

    edge_tags: dict[tuple[int, int], set[tuple[str, str]]] = defaultdict(set)
    neighborhood_set = set(neighborhood)

    for row in ownership_df.itertuples(index=False):
        if row.parent_id in neighborhood_set and row.child_id in neighborhood_set:
            u = node_idx_map[row.parent_id]
            v = node_idx_map[row.child_id]
            edge_tags[(u, v)].add(("OWNERSHIP", _stake_bucket(float(row.ownership_pct))))

    for row in recent_tx_df.itertuples(index=False):
        if row.sender_id in neighborhood_set and row.receiver_id in neighborhood_set:
            u = node_idx_map[row.sender_id]
            v = node_idx_map[row.receiver_id]
            edge_tags[(u, v)].add(("TRANSACTION", _amount_bucket(float(row.amount_usd))))

    for (u, v), tags in edge_tags.items():
        sorted_tags = sorted(tags)
        rel_types = "+".join(sorted({t[0] for t in sorted_tags}))
        amt_buckets = "+".join(sorted({t[1] for t in sorted_tags}))
        G.add_edge(
            u,
            v,
            relation_type=rel_types,
            amount_bucket=amt_buckets,
            edge_label=f"{rel_types}|{amt_buckets}",
        )

    topology_hash = nx.weisfeiler_lehman_graph_hash(
        G,
        node_attr="node_label",
        edge_attr="edge_label",
        iterations=3,
    )

    # Traverse upstream ownership_edges to compute cumulative effective UBO across >= 2 hops
    upstream_adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for row in ownership_df.itertuples(index=False):
        upstream_adj[row.child_id].append((row.parent_id, float(row.ownership_pct)))

    ancestor_effective_pct: dict[str, float] = defaultdict(float)

    def _dfs_upstream(curr: str, cum_pct: float, hops: int, visited: set[str]) -> None:
        for parent_id, pct in upstream_adj.get(curr, ()):
            if parent_id in visited:
                continue
            new_pct = cum_pct * pct
            new_hops = hops + 1
            if new_hops >= 2:
                ancestor_effective_pct[parent_id] += new_pct
            visited.add(parent_id)
            _dfs_upstream(parent_id, new_pct, new_hops, visited)
            visited.remove(parent_id)

    _dfs_upstream(entity_id, 1.0, 0, {entity_id})

    max_effective_ubo_pct = round(max(ancestor_effective_pct.values(), default=0.0), 6)
    hidden_ubo_breach = any(pct >= 0.25 for pct in ancestor_effective_pct.values())

    # Direct or 1-hop sanctions proximity across ownership and recent transactions
    one_hop_entities = {eid for eid, dist in hop_dist.items() if dist <= 1}
    sanctions_proximity_hit = any(
        bool(entity_lookup[eid]["is_sanctioned"]) for eid in one_hop_entities
    )

    structuring_tx_count = _compute_24h_structuring_count(recent_tx_df, entity_id)

    risk_flags: list[str] = []
    if hidden_ubo_breach:
        risk_flags.append("HIDDEN_UBO_25PCT")
    if sanctions_proximity_hit:
        risk_flags.append("SANCTIONS_PROXIMITY")
    if structuring_tx_count >= 4:
        risk_flags.append("STRUCTURING_24H")

    return {
        "entity_id": entity_id,
        "topology_hash": topology_hash,
        "hidden_ubo_breach": bool(hidden_ubo_breach),
        "max_effective_ubo_pct": float(max_effective_ubo_pct),
        "sanctions_proximity_hit": bool(sanctions_proximity_hit),
        "structuring_tx_count": int(structuring_tx_count),
        "risk_flags": risk_flags,
    }
