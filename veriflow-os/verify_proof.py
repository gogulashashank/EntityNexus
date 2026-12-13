import argparse
import hashlib
import json
from pathlib import Path
import sys


def _hash_pair(left_hex: str, right_hex: str) -> str:
    return hashlib.sha256(bytes.fromhex(left_hex) + bytes.fromhex(right_hex)).hexdigest()


def verify_proof(leaf_hash: str, proof: list[dict], expected_root: str) -> bool:
    try:
        if not isinstance(leaf_hash, str) or len(leaf_hash) != 64:
            return False
        bytes.fromhex(leaf_hash)
        curr = leaf_hash.lower()

        for step in proof:
            pos = step["position"]
            sibling = step["hash"]
            if not isinstance(sibling, str) or len(sibling) != 64:
                return False
            bytes.fromhex(sibling)
            sibling_norm = sibling.lower()
            if pos == "left":
                curr = _hash_pair(sibling_norm, curr)
            elif pos == "right":
                curr = _hash_pair(curr, sibling_norm)
            else:
                return False

        return curr == expected_root.lower()
    except (ValueError, KeyError, TypeError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Standalone zero-dependency verifier for VeriFlow OS Merkle audit proofs."
    )
    parser.add_argument("--manifest", required=True, help="Path to merkle_<batch_id>.json manifest")
    parser.add_argument("--intent-id", required=True, help="Target intent_id to verify")
    parser.add_argument("--receipt-hash", default=None, help="Optional receipt hash override for tamper testing")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        print("INVALID_PROOF")
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    record = manifest.get("records", {}).get(args.intent_id)
    if record is None:
        print("INVALID_PROOF")
        return 1

    target_hash = args.receipt_hash if args.receipt_hash is not None else record["audit_receipt_hash"]
    is_valid = verify_proof(target_hash, record["proof"], manifest["merkle_root"])

    if is_valid:
        print("VALID_INCLUSION_PROOF")
        return 0
    print("INVALID_PROOF")
    return 1


if __name__ == "__main__":
    sys.exit(main())
