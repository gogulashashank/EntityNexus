import json
import re
import subprocess
import sys

from config import BASE_DIR, EXPORT_DIR
from src.export_bi import _default_eval_decisions
from src.merkle_auditor import (
    build_merkle_tree,
    commit_audit_batch,
    verify_inclusion_proof,
)
from src.policy_gate import run_adversarial_eval_suite


def _flip_hex_char(hex_str: str) -> str:
    first = "1" if hex_str[0] == "0" else "0"
    return first + hex_str[1:]


def test_build_merkle_tree_odd_and_even_batches() -> None:
    eval_report = run_adversarial_eval_suite()
    even_leaves = [row["audit_receipt_hash"] for row in eval_report["results"]]
    assert len(even_leaves) == 6

    even_root, even_proofs = build_merkle_tree(even_leaves)
    assert re.fullmatch(r"[0-9a-f]{64}", even_root) is not None
    assert len(even_proofs) == 6
    for leaf, proof in zip(even_leaves, even_proofs):
        assert verify_inclusion_proof(leaf, proof, even_root) is True

    # Tampering 1 character fails proof verification
    tampered_leaf = _flip_hex_char(even_leaves[0])
    assert verify_inclusion_proof(tampered_leaf, even_proofs[0], even_root) is False

    # Odd batch (5 leaves) promotes trailing node directly
    odd_leaves = even_leaves[:5]
    odd_root, odd_proofs = build_merkle_tree(odd_leaves)
    assert re.fullmatch(r"[0-9a-f]{64}", odd_root) is not None
    assert len(odd_proofs) == 5
    for leaf, proof in zip(odd_leaves, odd_proofs):
        assert verify_inclusion_proof(leaf, proof, odd_root) is True
    assert verify_inclusion_proof(_flip_hex_char(odd_leaves[-1]), odd_proofs[-1], odd_root) is False


def test_commit_audit_batch_and_standalone_cli() -> None:
    decisions = _default_eval_decisions()
    manifest_path = commit_audit_batch(decisions, batch_id="BATCH-001")

    assert manifest_path == EXPORT_DIR / "merkle_BATCH-001.json"
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["batch_id"] == "BATCH-001"
    assert manifest["leaf_count"] == len(decisions)
    assert re.fullmatch(r"[0-9a-f]{64}", manifest["merkle_root"]) is not None

    target_decision = decisions[2]
    cli_path = BASE_DIR / "verify_proof.py"

    valid_proc = subprocess.run(
        [
            sys.executable,
            str(cli_path),
            "--manifest",
            str(manifest_path),
            "--intent-id",
            target_decision.intent_id,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert valid_proc.returncode == 0
    assert "VALID_INCLUSION_PROOF" in valid_proc.stdout

    tampered_hash = _flip_hex_char(target_decision.audit_receipt_hash)
    tampered_proc = subprocess.run(
        [
            sys.executable,
            str(cli_path),
            "--manifest",
            str(manifest_path),
            "--intent-id",
            target_decision.intent_id,
            "--receipt-hash",
            tampered_hash,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert tampered_proc.returncode == 1
    assert "INVALID_PROOF" in tampered_proc.stdout
