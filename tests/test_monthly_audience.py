"""
EntityNexus — Monthly Production Audience Test Suite (200 Users / Month)
Validates that each of the 29 statutory compliance test cases withstands the full
monthly target audience throughput with 100% determinism, zero data race corruption,
and sub-100ms response latencies.
"""

import pytest
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tests.load_simulator import run_monthly_audience_simulation

def test_monthly_audience_200_users_full_journey():
    """
    Executes 200 distinct user sessions across:
    1. Registry browsing & search
    2. Deep ownership unwrapping & recursive UBO tracing
    3. SRA legal conflict detection
    4. OFSI 50% aggregate sanctions evaluation
    5. ECCTA 2023 verification scoring
    6. Automated NCA SAR draft generation
    7. Cryptographic SHA-256 vault sealing & online verification
    8. Continuous Delta watchdog monitoring
    """
    success = run_monthly_audience_simulation(total_users=200, concurrency=10)
    assert success is True
