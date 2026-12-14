# VeriFlow — Payment Control Lab & Pre-Settlement Review Workbench

**Live Demo:** https://veriflow-os.vercel.app

VeriFlow is a sandbox control environment with two connected workflows:

1. **Policy Lab (`/policy-lab`, primary workflow):** Replays 1,000 deterministic synthetic supplier payments (`vf-supplier-batch-2026.12-v1`, seed `20261211`) across two versioned policies — **Policy A (Baseline)** and **Policy B (+ `VF-BNK-01` Unverified Bank-Detail Change Hold)** — so finance and fraud teams can see changed decisions, scripted high-risk coverage, legitimate newly held volume, and team review capacity before activating a rule in sandbox.
2. **$75,000 Case Review (`/?demo=flagship`, secondary case workflow):** Demonstrates single-payment explainability (`VF-OWN-01`), dual-control separation of duties (`HTTP 403` on self-approval), pre-dispatch binding & stale-approval pause (`simulate-screening-v2`), incomplete check recovery (`ownership_timeout`), and idempotent simulated dispatch.

> **Important Scope Notice:** All supplier payments, account numbers, policy thresholds (`VF-BASE-LARGE-01`, `VF-OWN-01`, `VF-BNK-01`), reviewer personas, and simulated dispatches are **synthetic portfolio simulations**. No live payment rail is connected, no real account details are accepted, and **no money moves**.

## How Policy Lab Works

1. **Single Shared Evaluator (`evaluate_payment()` in `src/policy_lab.py`):**
   - Evaluates one `payment_input` dictionary at a time for both the 1,000-payment batch replay (`GET /api/policy-lab/replay`) and individual case drill-down (`GET /api/policy-lab/payments/{payment_id}`).
   - Reads only operational payment inputs (`amount_usd`, `intermediary_count`, `screening_status`, `bank_details_changed`, `bank_change_verification_status`). Synthetic `eval_label` tags (`routine_legitimate`, `legitimate_bank_change`, `scripted_high_risk`) are strictly held out for replay benchmarking and can never alter a payment decision.
   - Keeps `not_verified` and `verification_failed` distinct across evidence objects, reasons, and next actions.
2. **Baseline Policy A vs. Proposed Policy B:**
   - **Policy A (`VF-POL-A-2026.12-v1`):** Holds payments matching `VF-BASE-LARGE-01` (`>= $100,000` demo threshold), `VF-OWN-01` (`>= $50,000` with `3+` intermediaries), `VF-SCR-01` (potential screening match), or `VF-INC-01` (failed screening check).
   - **Policy B (`VF-POL-B-2026.12-v1`):** Applies all Policy A rules plus **`VF-BNK-01`**, holding payments where supplier destination details changed and independent verification is `not_verified` or `verification_failed`. Independently `verified` changes pass without triggering `VF-BNK-01` (while still obeying Policy A thresholds such as `>= $100,000`).
3. **Decision Recording & Explicit Sandbox Activation:**
   - Saving an outcome (`approve_sandbox`, `request_revision`, `keep_baseline`) with a written rationale persists the dataset version, policy versions, comparison counts, and review capacity via `src/db_store.py` (shared PostgreSQL when `DATABASE_URL`/`POSTGRES_URL` is configured; automatic SQLite fallback locally).
   - Saving a decision does **not** automatically activate Policy B. Explicit sandbox activation (`POST /api/policy-lab/activate`, requiring a saved `approve_sandbox` decision) switches `evaluate-sample` runs to Policy B while preserving Policy A for one-click restore (`POST /api/policy-lab/revert`).
4. **Shadow Mode (Documented Future Capability):**
   - Fixed-seed batch replay in Policy Lab runs offline against synthetic fixtures and is **not** shadow mode. Shadow mode — evaluating a candidate policy against live incoming payment events without affecting real settlement decisions — is deferred to a future stage.

## Real vs. Simulated Components

| Component | Real / Enforced Behavior | Simulated / Boundary |
| --- | --- | --- |
| Policy replay & drill-down | Shared deterministic evaluator in `src/policy_lab.py`; rule attribution, heuristic ops-hours effort, structured verification evidence, and sensitivity frontier reconcile dynamically from replay outputs | Default 1,000-payment batch uses synthetic fixture seed `20261211` (`Synthetic data · No money moves`); uploaded anonymized CSV batches (or 250-row Marketplace sample) are evaluated strictly in memory |
| Sandbox decision & activation | Persisted per session via `src/db_store.py` (PostgreSQL / SQLite fallback); requires explicit activation (`approve_sandbox` check) and supports instant revert | Demo policy versions apply inside this sandbox session only; no production traffic routing |
| Dual-control & dispatch guard | Server-side self-approval block (`HTTP 403`), approval binding (`HTTP 409` on screening v2 / payment change), PK dispatch lock | Simulated reviewer personas (`Maya Lin`, `David Okafor`); simulated dispatch moves zero funds |
| Persistence | Partitioned by `X-VeriFlow-Session` via `src/db_store.py` (PostgreSQL via `psycopg` when `DATABASE_URL`/`POSTGRES_URL` is configured; SQLite fallback otherwise) | Local/fallback SQLite uses local `data/` (or ephemeral worker `/tmp` if no Postgres env var is attached) |

## Running Locally & Running Tests

```bash
# 1. Run full backend test suite (52 tests across Policy Lab, Case Review, and Postgres/SQLite storage)
cd veriflow-os
pytest -v

# 2. Start FastAPI backend
uvicorn api:app --reload --port 8000

# 3. Typecheck and build the React + TypeScript frontend
cd frontend
npx tsc -b && npm run build

# 4. Run frontend dev server (optional, proxies /api to :8000)
npm run dev -- --port 5173
```
