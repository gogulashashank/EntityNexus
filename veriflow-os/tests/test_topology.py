import re

import duckdb

from src.ledger_generator import DB_PATH, build_synthetic_ledger
from src.topology_verifier import verify_counterparty_topology


def test_build_synthetic_ledger_tables_and_counts() -> None:
    db_path = build_synthetic_ledger(seed=42)
    assert db_path == DB_PATH
    assert db_path.exists()

    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        entity_count = conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
        sanctioned_count = conn.execute(
            "SELECT COUNT(*) FROM entities WHERE is_sanctioned = TRUE"
        ).fetchone()[0]
        edge_count = conn.execute("SELECT COUNT(*) FROM ownership_edges").fetchone()[0]
        tx_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    finally:
        conn.close()

    assert entity_count == 300
    assert sanctioned_count >= 5
    assert edge_count > 0
    assert tx_count > 25_000


def test_verify_counterparty_topology_shell_ring_and_pii_invariance() -> None:
    db_path = build_synthetic_ledger(seed=42)

    result = verify_counterparty_topology("ENT_264", db_path=db_path)

    assert isinstance(result["topology_hash"], str)
    assert re.fullmatch(r"[0-9a-f]{32}", result["topology_hash"]) is not None
    assert result["hidden_ubo_breach"] is True
    assert result["max_effective_ubo_pct"] >= 0.25
    assert "HIDDEN_UBO_25PCT" in result["risk_flags"]
    assert result["structuring_tx_count"] >= 4
    assert "STRUCTURING_24H" in result["risk_flags"]

    # Alter legal_name (PII) in DuckDB and verify topology_hash remains invariant
    conn = duckdb.connect(str(db_path))
    try:
        conn.execute(
            """
            UPDATE entities
            SET legal_name = 'Renamed Shell Vehicle XYZ LLC'
            WHERE entity_id IN ('ENT_260', 'ENT_261', 'ENT_262', 'ENT_263', 'ENT_264')
            """
        )
    finally:
        conn.close()

    result_after_rename = verify_counterparty_topology("ENT_264", db_path=db_path)
    assert result_after_rename["topology_hash"] == result["topology_hash"]

    # Rebuild clean deterministic ledger after mutation test
    build_synthetic_ledger(seed=42)
