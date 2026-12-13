import hashlib
import json
from pathlib import Path

from config import EXPORT_DIR
from src.policy_gate import PolicyDecision


def _hash_pair(left_hex: str, right_hex: str) -> str:
    """Compute SHA-256 hash of two concatenated 32-byte digests."""
    return hashlib.sha256(bytes.fromhex(left_hex) + bytes.fromhex(right_hex)).hexdigest()


def build_merkle_tree(leaf_hashes: list[str]) -> tuple[str, list[list[dict]]]:
    """Build an RFC 9162-style binary SHA-256 Merkle tree promoting odd trailing nodes."""
    if not leaf_hashes:
        raise ValueError("leaf_hashes must be non-empty.")

    for leaf in leaf_hashes:
        if not isinstance(leaf, str) or len(leaf) != 64:
            raise ValueError(f"Invalid leaf hash length/type: {leaf!r}")
        bytes.fromhex(leaf)

    n = len(leaf_hashes)
    proofs: list[list[dict]] = [[] for _ in range(n)]
    level: list[str] = [leaf.lower() for leaf in leaf_hashes]
    groups: list[list[int]] = [[i] for i in range(n)]

    while len(level) > 1:
        next_level: list[str] = []
        next_groups: list[list[int]] = []

        for j in range(0, len(level), 2):
            if j + 1 < len(level):
                left_hash = level[j]
                right_hash = level[j + 1]
                for idx in groups[j]:
                    proofs[idx].append({"position": "right", "hash": right_hash})
                for idx in groups[j + 1]:
                    proofs[idx].append({"position": "left", "hash": left_hash})
                next_level.append(_hash_pair(left_hash, right_hash))
                next_groups.append(groups[j] + groups[j + 1])
            else:
                next_level.append(level[j])
                next_groups.append(groups[j])

        level = next_level
        groups = next_groups

    return level[0], proofs


def verify_inclusion_proof(
    leaf_hash: str,
    proof: list[dict],
    expected_root: str,
) -> bool:
    """Recompute Merkle root from leaf_hash and inclusion proof and compare to expected_root."""
    try:
        if not isinstance(leaf_hash, str) or len(leaf_hash) != 64:
            return False
        bytes.fromhex(leaf_hash)
        curr = leaf_hash.lower()

        for step in proof:
            pos = step["position"]
            sibling_hash = step["hash"]
            if not isinstance(sibling_hash, str) or len(sibling_hash) != 64:
                return False
            bytes.fromhex(sibling_hash)
            sibling_norm = sibling_hash.lower()
            if pos == "left":
                curr = _hash_pair(sibling_norm, curr)
            elif pos == "right":
                curr = _hash_pair(curr, sibling_norm)
            else:
                return False

        return curr == expected_root.lower()
    except (ValueError, KeyError, TypeError):
        return False


def commit_audit_batch(
    decisions: list[PolicyDecision],
    batch_id: str = "BATCH-001",
) -> Path:
    """Commit a batch of PolicyDecision receipt hashes into a Merkle manifest JSON file."""
    if not decisions:
        raise ValueError("decisions must be non-empty.")

    export_dir = Path(EXPORT_DIR)
    export_dir.mkdir(parents=True, exist_ok=True)

    leaf_hashes = [d.audit_receipt_hash for d in decisions]
    merkle_root, proofs = build_merkle_tree(leaf_hashes)

    records = {
        decision.intent_id: {
            "decision": decision.decision,
            "audit_receipt_hash": decision.audit_receipt_hash,
            "proof": proofs[i],
        }
        for i, decision in enumerate(decisions)
    }

    manifest = {
        "batch_id": batch_id,
        "leaf_count": len(decisions),
        "merkle_root": merkle_root,
        "records": records,
    }

    manifest_path = export_dir / f"merkle_{batch_id}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path
