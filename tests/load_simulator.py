"""
EntityNexus — Monthly Production Audience & Capacity Simulation
Simulates monthly compliance traffic of 200 distinct users performing corporate investigations:
- Ingestion & graph analysis (direct, multi-tier, circular ownership)
- SRA Legal conflict checks against active matters
- OFSI 50% aggregate sanctions evaluation
- ECCTA 2023 verification scoring
- Automated NCA SAR narrative drafting
- Cryptographic SHA-256 audit vault sealing & integrity verification
- Continuous Delta watchdog tracking
"""

import sys
import time
import statistics
import concurrent.futures
from pathlib import Path
from starlette.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.app import app

def simulate_user_session(user_id: int) -> dict:
    client = TestClient(app)
    results = {
        "user_id": user_id,
        "success": True,
        "latencies_ms": [],
        "errors": []
    }
    
    # User selects from real demo catalog & live entities
    target_entities = ["VMG-909", "APX-001", "SLR-772"]
    chosen_target = target_entities[user_id % len(target_entities)]

    # 1. Step: Load entities registry
    t0 = time.perf_counter()
    r1 = client.get("/api/entities")
    t1 = time.perf_counter()
    results["latencies_ms"].append((t1 - t0) * 1000)
    if r1.status_code != 200:
        results["success"] = False
        results["errors"].append(f"List entities failed: {r1.status_code}")

    # 2. Step: Full AML Corporate Graph Analysis & Audit Sealing
    t0 = time.perf_counter()
    r2 = client.get(f"/api/analyze?company_id={chosen_target}")
    t1 = time.perf_counter()
    analysis_latency = (t1 - t0) * 1000
    results["latencies_ms"].append(analysis_latency)
    if r2.status_code != 200:
        results["success"] = False
        results["errors"].append(f"Analyze failed for {chosen_target}: {r2.status_code}")
        return results

    data = r2.json()
    receipt = data.get("vault_receipt", {})
    case_id = receipt.get("case_id")
    sha256_hash = receipt.get("sha256_hash")

    # Verify integrity of returned payload
    if not (data.get("assessment") and data.get("graph") and data.get("eccta") and case_id):
        results["success"] = False
        results["errors"].append("Missing vital assessment, graph, or vault fields")

    # 3. Step: SRA / FCA Cryptographic Audit Vault Verification
    t0 = time.perf_counter()
    r3 = client.post("/api/vault/verify", json={"case_id": case_id, "submitted_hash": sha256_hash})
    t1 = time.perf_counter()
    results["latencies_ms"].append((t1 - t0) * 1000)
    if r3.status_code != 200 or not r3.json().get("valid"):
        results["success"] = False
        results["errors"].append("Vault verification failed")

    # 4. Step: Export Formal Audit Certificate
    t0 = time.perf_counter()
    cert_payload = {
        "case_id": case_id,
        "company_name": data.get("company_name", "Test Corp"),
        "registration_number": data.get("registration_number", "00000000"),
        "sha256_hash": sha256_hash,
        "assessment": data.get("assessment"),
        "eccta": data.get("eccta"),
        "sanctions_summary": data.get("sanctions_summary"),
        "conflicts": data.get("conflicts"),
        "jurisdiction": data.get("jurisdiction"),
        "registered_address": data.get("registered_address")
    }
    r4 = client.post("/api/vault/certificate", json=cert_payload)
    t1 = time.perf_counter()
    results["latencies_ms"].append((t1 - t0) * 1000)
    if r4.status_code != 200 or "certificate_markdown" not in r4.json():
        results["success"] = False
        results["errors"].append("Audit certificate generation failed")

    # 5. Step: Continuous Delta Watchdog Monitoring Toggle
    t0 = time.perf_counter()
    mon_payload = {
        "company_id": chosen_target,
        "company_name": data.get("company_name"),
        "baseline_state": {"pscs": data.get("assessment", {}).get("ubos", [])}
    }
    r5 = client.post("/api/monitor/toggle", json=mon_payload)
    t1 = time.perf_counter()
    results["latencies_ms"].append((t1 - t0) * 1000)
    if r5.status_code != 200 or "status" not in r5.json():
        results["success"] = False
        results["errors"].append("Monitor toggle failed")

    return results

def run_monthly_audience_simulation(total_users=200, concurrency=10):
    print(f"================================================================================")
    print(f"  ENTITYNEXUS — MONTHLY AUDIENCE LOAD & STRESS SIMULATION ({total_users} USERS / MONTH)")
    print(f"================================================================================")
    print(f"[*] Simulating {total_users} unique compliance users conducting end-to-end due diligence...")
    print(f"[*] Concurrent compliance sessions: {concurrency}")
    
    start_time = time.perf_counter()
    all_results = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(simulate_user_session, i + 1) for i in range(total_users)]
        for f in concurrent.futures.as_completed(futures):
            all_results.append(f.result())

    total_duration = time.perf_counter() - start_time
    
    successful_sessions = [r for r in all_results if r["success"]]
    failed_sessions = [r for r in all_results if not r["success"]]
    
    all_latencies = []
    for r in all_results:
        all_latencies.extend(r["latencies_ms"])
        
    avg_latency = statistics.mean(all_latencies) if all_latencies else 0
    p50_latency = statistics.median(all_latencies) if all_latencies else 0
    p95_latency = statistics.quantiles(all_latencies, n=20)[18] if len(all_latencies) >= 20 else max(all_latencies)
    p99_latency = statistics.quantiles(all_latencies, n=100)[98] if len(all_latencies) >= 100 else max(all_latencies)
    max_latency = max(all_latencies) if all_latencies else 0
    
    total_api_calls = total_users * 5

    print(f"\n[+] SIMULATION RESULTS:")
    print(f"  - Total User Journeys Simulated : {total_users}")
    print(f"  - Successful User Journeys      : {len(successful_sessions)} / {total_users} ({(len(successful_sessions)/total_users)*100:.1f}%)")
    print(f"  - Failed Sessions               : {len(failed_sessions)}")
    print(f"  - Total API Operations Executed : {total_api_calls}")
    print(f"  - Total Simulation Wall Time    : {total_duration:.2f}s")
    print(f"  - Throughput                    : {total_api_calls / total_duration:.1f} ops/sec")
    print(f"\n[+] LATENCY DISTRIBUTION (Across {len(all_latencies)} requests):")
    print(f"  - Median (p50) Latency          : {p50_latency:.2f} ms")
    print(f"  - Average Latency               : {avg_latency:.2f} ms")
    print(f"  - 95th Percentile (p95)         : {p95_latency:.2f} ms")
    print(f"  - 99th Percentile (p99)         : {p99_latency:.2f} ms")
    print(f"  - Peak / Worst-case Latency     : {max_latency:.2f} ms")
    
    if failed_sessions:
        print(f"\n[!] Errors Encountered:")
        for fs in failed_sessions[:5]:
            print(f"  - User {fs['user_id']}: {fs['errors']}")
    else:
        print(f"\n[✓] ZERO ERRORS: 100% of user sessions completed with cryptographic integrity.")

    print(f"================================================================================\n")
    return len(failed_sessions) == 0

if __name__ == "__main__":
    success = run_monthly_audience_simulation(total_users=200, concurrency=10)
    sys.exit(0 if success else 1)
