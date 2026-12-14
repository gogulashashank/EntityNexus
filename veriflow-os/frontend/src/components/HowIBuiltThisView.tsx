import { ArrowRight, CheckCircle2, Database, Layers, Terminal } from "lucide-react";

export function HowIBuiltThisView() {
  return (
    <div className="space-y-6 max-w-5xl mx-auto">
      <section className="soft-card p-6 sm:p-8 space-y-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Architecture &amp; Scope Boundaries
        </div>
        <h2 className="text-2xl font-bold text-slate-900">
          How VeriFlow Payment Control Lab Is Built (Real vs. Simulated)
        </h2>
        <p className="text-[15px] text-slate-600 leading-relaxed">
          VeriFlow combines two connected sandbox workflows: the <strong>Policy Lab</strong> (which replays 1,000 synthetic supplier payments across Policy A and Policy B using one shared evaluator to measure workload and changed decisions before turning a rule on) and the <strong>$75,000 Case Review</strong> workbench (which enforces dual control, approval binding, and pre-dispatch re-verification).
        </p>

        {/* Decision Flow */}
        <div className="pt-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
            Policy Lab &amp; Case Review Flow
          </div>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            {[
              {
                step: "1. Deterministic Replay",
                detail:
                  "Run Policy A (Baseline) and Policy B (+ VF-BNK-01 unverified bank-change hold) over 1,000 fixed-seed synthetic payments.",
              },
              {
                step: "2. Case Drill-Down",
                detail:
                  "Inspect any changed payment using the exact same evaluator, separating 'not_verified' from 'verification_failed' evidence.",
              },
              {
                step: "3. Policy Decision & Sandbox",
                detail:
                  "Save a reasoned outcome; optionally activate Policy B in the isolated sandbox so sample evaluations enforce VF-BNK-01 (and restore Policy A anytime).",
              },
              {
                step: "4. Dual-Control Case Review",
                detail:
                  "Open the $75,000 ownership case to test analyst/approver separation, screening v2 stale-approval pause, and idempotent dispatch.",
              },
            ].map((item, idx) => (
              <div
                key={item.step}
                className="rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-1.5 relative"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-900">{item.step}</span>
                  {idx < 3 && (
                    <ArrowRight className="w-3.5 h-3.5 text-slate-400 hidden md:block" />
                  )}
                </div>
                <p className="text-xs text-slate-600 leading-relaxed">{item.detail}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Real vs Simulated Boundary Table */}
      <section className="soft-card p-6 sm:p-8 space-y-4">
        <div className="flex items-center gap-2">
          <Layers className="w-5 h-5 text-slate-700" />
          <h3 className="text-lg font-bold text-slate-900">
            What Is Enforced vs. What Is Simulated
          </h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-5 space-y-2.5">
            <div className="text-sm font-bold text-emerald-900 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-700" />
              <span>Real &amp; Backend-Enforced</span>
            </div>
            <ul className="text-xs text-slate-700 space-y-2 list-disc pl-4">
              <li>
                <strong>Single shared evaluator &amp; label isolation:</strong> <code>evaluate_payment()</code> in <code>src/policy_lab.py</code> reads only <code>payment_input</code> fields for both the 1,000-payment batch and case drill-down; held-out synthetic outcome labels cannot affect decisions.
              </li>
              <li>
                <strong>Server-side sandbox policy state:</strong> Saved decisions remain inactive until explicitly activated via <code>POST /api/policy-lab/activate</code> (requires <code>approve_sandbox</code>), and <code>revert</code> restores Policy A cleanly.
              </li>
              <li>
                <strong>Dual-control &amp; dispatch binding ($75k case):</strong> Same-actor self-approval rejection (HTTP 403), stale-approval invalidation (HTTP 409), and idempotent dispatch uniqueness via server-side primary-key constraints (Neon PostgreSQL / SQLite fallback).
              </li>
              <li>
                <strong>In-memory BYO CSV &amp; rule attribution:</strong> Anonymized payment CSV batches (or the 250-row Marketplace Payouts sample) are validated and replayed strictly in memory via <code>POST /api/policy-lab/replay-custom</code> without writing uploaded rows to persistent storage.
              </li>
              <li>
                <strong>Session isolation:</strong> Policy decisions, sandbox state, and review cases are partitioned by <code>X-VeriFlow-Session</code>.
              </li>
            </ul>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-5 space-y-2.5">
            <div className="text-sm font-bold text-amber-950 flex items-center gap-2">
              <Database className="w-4 h-4 text-amber-700" />
              <span>Simulated / Future Scope</span>
            </div>
            <ul className="text-xs text-slate-700 space-y-2 list-disc pl-4">
              <li>
                <strong>Synthetic batch &amp; zero money movement:</strong> All 1,000 supplier payments, bank-change logs, and sample evaluations are synthetic (<code>vf-supplier-batch-2026.12-v1</code>); no customer data or live bank rails exist.
              </li>
              <li>
                <strong>Demo thresholds:</strong> The $100,000 baseline large-payment threshold (<code>VF-BASE-LARGE-01</code>), $50,000 / 3-intermediary rule (<code>VF-OWN-01</code>), and <code>VF-BNK-01</code> are sandbox demo rules, not legal thresholds.
              </li>
              <li>
                <strong>Future capability — Shadow Mode:</strong> Replaying a fixed offline batch here is not shadow mode. True shadow mode (evaluating a candidate policy on live incoming traffic without altering real settlement decisions) is out of scope for this release.
              </li>
              <li>
                <strong>Dual-backend persistence:</strong> Uses shared PostgreSQL (via <code>psycopg</code> v3, compatible with Neon/Vercel Postgres using <code>prepare_threshold=None</code>) when <code>DATABASE_URL</code>/<code>POSTGRES_URL</code> is configured, with automatic SQLite fallback (<code>data/</code> locally or worker-local <code>/tmp</code> if unset).
              </li>
            </ul>
          </div>
        </div>
      </section>

      {/* Design Trade-off & Running Tests */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <section className="soft-card p-6 space-y-3">
          <h3 className="text-base font-bold text-slate-900">
            One Key Design Trade-Off
          </h3>
          <p className="text-sm text-slate-600 leading-relaxed">
            Policy Lab uses a deterministic Python generator seeded with <code>20261211</code> and one shared <code>evaluate_payment()</code> function rather than precomputing static dashboard metrics or splitting batch SQL from case-level rules.
          </p>
          <p className="text-xs text-slate-500 leading-relaxed">
            <strong>Trade-off:</strong> Batch counts and case explanations can never drift out of sync, and anyone can verify totals cleanly from the API. The trade-off is that replaying custom uploaded customer CSVs or streaming live shadow traffic requires a dedicated worker queue later.
          </p>
        </section>

        <section className="soft-card p-6 space-y-3">
          <div className="flex items-center gap-2">
            <Terminal className="w-4 h-4 text-slate-700" />
            <h3 className="text-base font-bold text-slate-900">
              Run &amp; Verify Locally
            </h3>
          </div>
          <pre className="rounded-xl bg-slate-900 text-slate-100 p-4 text-xs font-mono overflow-x-auto leading-relaxed">
{`# 1. Run backend, Policy Lab & workbench tests (52 tests)
cd veriflow-os
pytest -v

# 2. Start FastAPI backend
uvicorn api:app --port 8000

# 3. Typecheck & build frontend
cd frontend
npx tsc -b && npm run build`}
          </pre>
        </section>
      </div>
    </div>
  );
}
