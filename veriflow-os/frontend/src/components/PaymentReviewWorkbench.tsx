import { useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Edit3,
  FileText,
  FlaskConical,
  History,
  Info,
  Landmark,
  Lock,
  RefreshCw,
  Send,
  ShieldAlert,
  UserCheck,
  XCircle,
} from "lucide-react";
import type {
  BankVerificationEvidence,
  ReviewActor,
  ReviewCase,
  ReviewScenarioSummary,
  ScreeningEvidence,
} from "../types";

interface PaymentReviewWorkbenchProps {
  scenarios: ReviewScenarioSummary[];
  sessionCases: ReviewCase[];
  reviewCase: ReviewCase | null;
  loading: boolean;
  mutating: boolean;
  errorMessage: string | null;
  onDismissError: () => void;
  onSelectScenario: (scenarioId: string) => void;
  onSelectSessionCase: (caseId: string) => void;
  onBackToPolicyLab: () => void;
  onCreateCustomCase: (params: {
    amount_usd: number;
    recipient_id: string;
    destination_country: string;
    stated_reason: string;
  }) => void;
  onPerformAction: (
    actorId: string,
    action:
      | "request_evidence"
      | "reject_payment"
      | "recommend_release"
      | "approve_release"
      | "resolve_screening_match",
    reason: string
  ) => Promise<boolean>;
  onSimulateScreeningV2: () => void;
  onUpdatePaymentTerms: (params: {
    amount_usd: number;
    destination_country: string;
    destination_account: string;
    reason: string;
  }) => Promise<boolean>;
  onRetryVerification: () => void;
  onVerifyBankChange: (actorId: string, note: string) => Promise<boolean>;
  onDispatch: (actorId: string) => void;
}

function formatMoney(amount: number, currency = "USD") {
  return `${currency === "USD" ? "$" : `${currency} `}${amount.toLocaleString("en-US")}`;
}

function formatTimestamp(iso: string | null | undefined) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}

function sourceBadgeStyle(sourceType: string) {
  if (sourceType === "live_lookup") {
    return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
  if (sourceType === "simulated_timeout" || sourceType === "simulated_update") {
    return "bg-amber-50 text-amber-800 border-amber-200";
  }
  return "bg-slate-100 text-slate-700 border-slate-200";
}

function sourceTypeLabel(sourceType: string) {
  switch (sourceType) {
    case "demo_fixture":
      return "Demo fixture";
    case "simulated_update":
      return "Simulated response";
    case "simulated_timeout":
      return "Simulated timeout";
    case "live_lookup":
      return "Live lookup";
    default:
      return "Demo fixture";
  }
}

function screeningStatusBadge(status: ScreeningEvidence["status"]) {
  switch (status) {
    case "no_match":
      return {
        text: "No match in demo screening data",
        cls: "bg-slate-100 text-slate-800 border-slate-200",
      };
    case "potential_match":
      return {
        text: "Potential match — Review required",
        cls: "bg-amber-50 text-amber-900 border-amber-300",
      };
    case "confirmed_sanctions_hit":
      return {
        text: "Confirmed sanctions hit (Demo fixture)",
        cls: "bg-red-50 text-red-900 border-red-300",
      };
    case "resolved_false_positive":
      return {
        text: "Potential match resolved (False positive)",
        cls: "bg-emerald-50 text-emerald-800 border-emerald-200",
      };
    case "check_failed":
      return {
        text: "Check failed",
        cls: "bg-amber-50 text-amber-900 border-amber-300",
      };
    default:
      return {
        text: "Not checked",
        cls: "bg-slate-100 text-slate-700 border-slate-200",
      };
  }
}

function caseStatusStyle(status: ReviewCase["status"]) {
  switch (status) {
    case "SIMULATED_DISPATCHED":
      return {
        badge: "bg-emerald-600 text-white border-emerald-600",
        card: "bg-emerald-50/50 border-emerald-200",
      };
    case "APPROVED_FOR_DISPATCH":
    case "READY_FOR_DISPATCH":
      return {
        badge: "bg-emerald-100 text-emerald-900 border-emerald-300",
        card: "bg-emerald-50/40 border-emerald-200",
      };
    case "PENDING_APPROVAL":
      return {
        badge: "bg-sky-100 text-sky-900 border-sky-300",
        card: "bg-sky-50/40 border-sky-200",
      };
    case "BLOCKED":
    case "REJECTED":
      return {
        badge: "bg-red-600 text-white border-red-600",
        card: "bg-red-50/40 border-red-200",
      };
    default:
      return {
        badge: "bg-amber-100 text-amber-950 border-amber-300",
        card: "bg-amber-50/40 border-amber-200",
      };
  }
}

function timelineActionLabel(action: string) {
  switch (action) {
    case "case_created":
      return "Payment submitted & evaluated";
    case "request_evidence":
      return "Evidence requested";
    case "reject_payment":
      return "Payment rejected";
    case "recommend_release":
      return "Release recommendation recorded";
    case "approve_release":
      return "Release authorization granted";
    case "screening_v2_received":
      return "New screening result v2 arrived — Approval invalidated";
    case "resolve_screening_match":
      return "Potential screening match resolved";
    case "payment_terms_updated":
      return "Payment terms modified — Fresh approval required";
    case "ownership_retry_completed":
      return "Ownership verification retried (prior timeout preserved)";
    case "simulated_dispatch":
      return "Simulated dispatch recorded";
    default:
      return action;
  }
}

function bankVerificationBadge(status: BankVerificationEvidence["status"]) {
  switch (status) {
    case "verified":
      return {
        text: "Independently verified",
        cls: "bg-emerald-50 text-emerald-800 border-emerald-200",
      };
    case "verification_failed":
      return {
        text: "Verification failed",
        cls: "bg-red-50 text-red-900 border-red-300",
      };
    case "not_verified":
      return {
        text: "Not verified",
        cls: "bg-amber-50 text-amber-900 border-amber-300",
      };
    default:
      return {
        text: "Unchanged account",
        cls: "bg-slate-100 text-slate-700 border-slate-200",
      };
  }
}

export function PaymentReviewWorkbench({
  scenarios,
  sessionCases,
  reviewCase,
  loading,
  mutating,
  errorMessage,
  onDismissError,
  onSelectScenario,
  onSelectSessionCase,
  onBackToPolicyLab,
  onCreateCustomCase,
  onPerformAction,
  onSimulateScreeningV2,
  onUpdatePaymentTerms,
  onRetryVerification,
  onVerifyBankChange,
  onDispatch,
}: PaymentReviewWorkbenchProps) {
  const [selectedActorId, setSelectedActorId] = useState<string>("analyst_maya");
  const [reasonText, setReasonText] = useState<string>("");
  const [localValidationError, setLocalValidationError] = useState<string | null>(null);
  const [bankVerifyNote, setBankVerifyNote] = useState<string>(
    "Confirmed updated destination account via out-of-band phone callback with supplier treasury contact."
  );
  const [bankVerifyError, setBankVerifyError] = useState<string | null>(null);
  const [showCustomForm, setShowCustomForm] = useState(false);
  const [showEditPayment, setShowEditPayment] = useState(false);
  const [showTechDigest, setShowTechDigest] = useState(false);
  const [showResolveBox, setShowResolveBox] = useState(false);
  const [resolveReason, setResolveReason] = useState(
    "Verified against registry passport & sanctions birth year: distinct unrelated party."
  );

  // Custom threshold test inputs
  const [customAmount, setCustomAmount] = useState<number>(49999);
  const [customRecipient, setCustomRecipient] = useState<string>("ENT_264");
  const [customCountry, setCustomCountry] = useState<string>("Luxembourg");
  const [customReason, setCustomReason] = useState<string>(
    "Threshold check for supplier payment"
  );

  // Material edit inputs
  const [editAmount, setEditAmount] = useState<number>(75000);
  const [editCountry, setEditCountry] = useState<string>("Luxembourg");
  const [editAccount, setEditAccount] = useState<string>("LU89-0019-4402-7710");
  const [editReason, setEditReason] = useState<string>(
    "Beneficiary updated settlement amount after invoice adjustment"
  );

  if (loading && !reviewCase) {
    return (
      <div className="soft-card p-8 flex items-center gap-3 text-slate-600">
        <RefreshCw className="w-5 h-5 animate-spin text-slate-500" />
        <span>Loading payment review case...</span>
      </div>
    );
  }

  if (!reviewCase) {
    return (
      <div className="soft-card p-8 space-y-4">
        <p className="text-slate-700 font-medium">
          Could not load a review case right now.
        </p>
        {errorMessage && (
          <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
            {errorMessage}
          </p>
        )}
        <button
          type="button"
          onClick={() => onSelectScenario("flagship_75k")}
          className="px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold cursor-pointer"
        >
          Run the $75,000 demo
        </button>
      </div>
    );
  }

  const actors: ReviewActor[] = reviewCase.actors
    ? Array.isArray(reviewCase.actors)
      ? reviewCase.actors
      : Object.values(reviewCase.actors)
    : [
        {
          actor_id: "analyst_maya",
          name: "Maya Lin",
          role: "analyst",
          label: "Maya Lin · Analyst (Simulated)",
        },
        {
          actor_id: "approver_david",
          name: "David Okafor",
          role: "approver",
          label: "David Okafor · Senior Approver (Simulated)",
        },
      ];
  const activeActor = actors.find((a) => a.actor_id === selectedActorId) ?? actors[0];

  const statusColors = caseStatusStyle(reviewCase.status);
  const screeningBadge = screeningStatusBadge(reviewCase.evidence.screening.status);
  const isHardBlocked = reviewCase.policy.outcome === "BLOCKED" || !reviewCase.policy.overridable;
  const isTerminal =
    reviewCase.status === "SIMULATED_DISPATCHED" || reviewCase.status === "REJECTED";
  const hasMultipleScreeningVersions = reviewCase.evidence.screening_history.length > 1;
  const isSameActorRecommender =
    reviewCase.active_recommendation?.actor_id === activeActor.actor_id;

  const submitDisposition = async (
    action:
      | "request_evidence"
      | "reject_payment"
      | "recommend_release"
      | "approve_release"
  ) => {
    setLocalValidationError(null);
    if (!reasonText.trim()) {
      setLocalValidationError("Please enter a written reason before recording a decision.");
      return;
    }
    const ok = await onPerformAction(activeActor.actor_id, action, reasonText.trim());
    if (ok) {
      setReasonText("");
    }
  };

  const handleResolveMatch = async () => {
    setLocalValidationError(null);
    if (!resolveReason.trim()) {
      setLocalValidationError("Please explain why the potential screening match is cleared.");
      return;
    }
    const ok = await onPerformAction(
      activeActor.actor_id,
      "resolve_screening_match",
      resolveReason.trim()
    );
    if (ok) {
      setShowResolveBox(false);
    }
  };

  const openEditPaymentDrawer = () => {
    setEditAmount(reviewCase.payment.amount_usd);
    setEditCountry(reviewCase.payment.destination_country);
    setEditAccount(reviewCase.payment.destination_account);
    setShowEditPayment((v) => !v);
  };

  const canAttemptDispatch =
    reviewCase.status === "APPROVED_FOR_DISPATCH" ||
    reviewCase.status === "READY_FOR_DISPATCH";

  return (
    <div className="space-y-6">
      {/* Secondary Scenarios Bar (Flagship highlighted first, other scenarios less prominent) */}
      <section aria-label="Demo scenarios" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 mr-1">
              Scenarios
            </span>
            {scenarios.map((s) => {
              const active = reviewCase.scenario_id === s.scenario_id;
              return (
                <button
                  key={s.scenario_id}
                  type="button"
                  disabled={mutating}
                  onClick={() => onSelectScenario(s.scenario_id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 ${
                    active
                      ? "bg-slate-900 text-white border-slate-900"
                      : s.is_flagship
                      ? "bg-white text-slate-900 border-slate-300 hover:bg-slate-50 font-semibold"
                      : "bg-slate-100/80 text-slate-600 border-slate-200 hover:bg-slate-200/70"
                  }`}
                >
                  {s.short_label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => setShowCustomForm((v) => !v)}
            className="text-xs font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1 cursor-pointer"
          >
            <span>Test threshold ($49,999 vs $50,000 / 2 vs 3 layers)</span>
            {showCustomForm ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </button>
        </div>

        {showCustomForm && (
          <div className="soft-card p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
            <label className="block space-y-1">
              <span className="text-xs font-medium text-slate-600">Amount (USD)</span>
              <input
                type="number"
                min={1}
                value={customAmount}
                onChange={(e) => setCustomAmount(Number(e.target.value) || 0)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-xs font-medium text-slate-600">Recipient chain</span>
              <select
                value={customRecipient}
                onChange={(e) => setCustomRecipient(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
              >
                <option value="ENT_264">Meridian Offshore Holdings (3 intermediaries)</option>
                <option value="ENT_263">Parent Holding 263 Ltd (2 intermediaries)</option>
                <option value="ENT_000">Apex Cloud Services UK (Direct / 0 intermediaries)</option>
              </select>
            </label>
            <label className="block space-y-1">
              <span className="text-xs font-medium text-slate-600">Destination</span>
              <input
                type="text"
                value={customCountry}
                onChange={(e) => setCustomCountry(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-xs font-medium text-slate-600">Payment note</span>
              <input
                type="text"
                value={customReason}
                onChange={(e) => setCustomReason(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
              />
            </label>
            <button
              type="button"
              disabled={mutating}
              onClick={() => {
                onCreateCustomCase({
                  amount_usd: customAmount,
                  recipient_id: customRecipient,
                  destination_country: customCountry,
                  stated_reason: customReason,
                });
                setShowCustomForm(false);
              }}
              className="px-4 py-2 rounded-lg bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 cursor-pointer"
            >
              Evaluate payment
            </button>
          </div>
        )}
      </section>

      {/* Session Case Queue (Switch between Policy Lab escalations and scenarios) */}
      {sessionCases.length > 0 && (
        <section
          aria-label="Session case queue"
          className="soft-card p-4 space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Session Review Queue ({sessionCases.length}{" "}
              {sessionCases.length === 1 ? "case" : "cases"})
            </span>
            {reviewCase.source_context?.origin === "policy_lab" && (
              <button
                type="button"
                onClick={onBackToPolicyLab}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-700 hover:text-indigo-900 cursor-pointer"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Back to Policy Lab</span>
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {sessionCases.map((c) => {
              const active = c.case_id === reviewCase.case_id;
              const isFromLab = c.source_context?.origin === "policy_lab";
              const st = caseStatusStyle(c.status);
              return (
                <button
                  key={c.case_id}
                  type="button"
                  disabled={loading || mutating}
                  onClick={() => onSelectSessionCase(c.case_id)}
                  className={`flex items-center gap-2 px-3 py-2 rounded-xl border text-xs transition cursor-pointer ${
                    active
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-800 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  <span className="font-mono font-semibold">
                    {c.source_context?.payment_id ?? c.case_id}
                  </span>
                  <span className={active ? "text-slate-300" : "text-slate-500"}>
                    {formatMoney(c.payment.amount_usd, c.payment.currency)}
                  </span>
                  {isFromLab && (
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                        active
                          ? "bg-indigo-500 text-white"
                          : "bg-indigo-50 text-indigo-800 border border-indigo-200"
                      }`}
                    >
                      From Policy Lab
                    </span>
                  )}
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                      active
                        ? "bg-white/15 text-white border-white/25"
                        : st.badge
                    }`}
                  >
                    {c.status_label}
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Policy Lab Escalation Origin Banner */}
      {reviewCase.source_context?.origin === "policy_lab" && (
        <section
          aria-label="Policy Lab escalation origin"
          className="rounded-2xl border border-indigo-200 bg-indigo-50/70 p-4 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-start gap-3">
            <FlaskConical className="w-5 h-5 text-indigo-700 shrink-0 mt-0.5" />
            <div className="space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-indigo-800">
                  Escalated from Policy Lab
                </span>
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-white border border-indigo-200 text-indigo-900">
                  {reviewCase.source_context.payment_id} · {reviewCase.source_context.dataset_version}
                </span>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-indigo-900 text-white">
                  {reviewCase.source_context.decision_change_summary}
                </span>
              </div>
              <p className="text-xs text-slate-700">
                Synthetic supplier payment escalated under {reviewCase.policy.policy_version}. Complete verification and dual-control approval before simulated dispatch.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onBackToPolicyLab}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-indigo-200 text-xs font-semibold text-indigo-800 hover:bg-indigo-100 cursor-pointer"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Policy Lab</span>
          </button>
        </section>
      )}

      {/* Live API or Validation Error Banner */}
      {(errorMessage || localValidationError) && (
        <div
          role="alert"
          className="rounded-xl border border-red-300 bg-red-50 px-4 py-3 flex items-start justify-between gap-3 text-sm text-red-900"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Action could not be completed</div>
              <p className="mt-0.5">{localValidationError || errorMessage}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              setLocalValidationError(null);
              onDismissError();
            }}
            className="text-xs font-semibold text-red-700 hover:underline cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Signature Stale-Approval Banner */}
      {reviewCase.stale_approval_notice && (
        <div
          role="status"
          className="rounded-2xl border-2 border-amber-400 bg-amber-50 p-5 space-y-4"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="w-6 h-6 text-amber-700 shrink-0 mt-0.5" />
            <div className="space-y-1 flex-1">
              <div className="text-xs font-bold uppercase tracking-wider text-amber-800">
                Release Paused — Prior Approval Invalidated
              </div>
              <p className="text-base font-semibold text-slate-900">
                {reviewCase.stale_approval_notice}
              </p>
            </div>
          </div>

          {hasMultipleScreeningVersions && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
              {reviewCase.evidence.screening_history.map((sv) => {
                const sb = screeningStatusBadge(sv.status);
                return (
                  <div
                    key={sv.version}
                    className={`rounded-xl border p-3.5 bg-white ${
                      sv.version === reviewCase.evidence.screening.version
                        ? "border-amber-300"
                        : "border-slate-200 opacity-85"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-slate-800">
                        Screening result v{sv.version}
                      </span>
                      <span
                        className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${sb.cls}`}
                      >
                        {sb.text}
                      </span>
                    </div>
                    <p className="text-xs text-slate-700 mt-1.5">{sv.summary}</p>
                    {sv.matched_subject && (
                      <div className="text-xs text-amber-900 font-medium mt-1">
                        Matched subject: {sv.matched_subject}
                        {sv.confidence && ` (${sv.confidence})`}
                      </div>
                    )}
                    <div className="text-[11px] text-slate-500 mt-1">
                      Checked {formatTimestamp(sv.checked_at)} · {sourceTypeLabel(sv.source_type)}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {reviewCase.evidence.screening.status === "potential_match" && !isTerminal && (
            <div className="pt-1">
              {!showResolveBox ? (
                <button
                  type="button"
                  onClick={() => setShowResolveBox(true)}
                  className="px-4 py-2 rounded-xl bg-amber-900 text-white text-sm font-semibold hover:bg-amber-950 cursor-pointer"
                >
                  Review &amp; resolve screening v2 potential match
                </button>
              ) : (
                <div className="rounded-xl bg-white border border-amber-300 p-4 space-y-3">
                  <div className="text-xs font-semibold text-slate-800">
                    Step 1 of recovery: Resolve potential screening match (fresh recommendation &amp; second-person approval will still be required)
                  </div>
                  <textarea
                    rows={2}
                    value={resolveReason}
                    onChange={(e) => setResolveReason(e.target.value)}
                    placeholder="Document why screening v2 is a false positive or how it was cleared..."
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={mutating}
                      onClick={handleResolveMatch}
                      className="px-4 py-2 rounded-lg bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 cursor-pointer"
                    >
                      Confirm false positive &amp; clear match
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowResolveBox(false)}
                      className="px-3 py-2 rounded-lg border border-slate-200 text-sm text-slate-600 cursor-pointer"
                    >
                      Cancel (keep held)
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Main Responsive 2-Column Workbench: Decision + Review on left, Ownership on right (below on mobile) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* LEFT COLUMN (7 cols): Decision Card, Evidence Summary, Reviewer Controls, Timeline */}
        <div className="lg:col-span-7 space-y-6">
          {/* Explainable Decision Card */}
          <section
            aria-label="Payment decision and evidence"
            className={`soft-card p-6 space-y-5 border-2 ${statusColors.card}`}
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Case {reviewCase.case_id} · {reviewCase.title}
                </div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <span
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-sm font-bold border ${statusColors.badge}`}
                  >
                    {reviewCase.status === "SIMULATED_DISPATCHED" ||
                    reviewCase.status === "APPROVED_FOR_DISPATCH" ? (
                      <CheckCircle2 className="w-4 h-4" />
                    ) : reviewCase.status === "BLOCKED" ||
                      reviewCase.status === "REJECTED" ? (
                      <XCircle className="w-4 h-4" />
                    ) : (
                      <ShieldAlert className="w-4 h-4" />
                    )}
                    <span>Outcome: {reviewCase.status_label}</span>
                  </span>

                  <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-white border border-slate-200 text-slate-700">
                    <Lock className="w-3.5 h-3.5 text-slate-500" />
                    <span>Funds status: {reviewCase.funds_status_label}</span>
                  </span>
                </div>
              </div>

              <div className="text-right">
                <div className="text-2xl font-bold font-mono-tabular text-slate-900">
                  {formatMoney(reviewCase.payment.amount_usd, reviewCase.payment.currency)}
                </div>
                <div className="text-xs text-slate-500">
                  To {reviewCase.payment.recipient_name}
                </div>
              </div>
            </div>

            {/* Separate Structured Fields: Payment & Policy */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Payment
                  </span>
                  {!isTerminal && (
                    <button
                      type="button"
                      onClick={openEditPaymentDrawer}
                      className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-slate-900 cursor-pointer"
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                      <span>Edit terms</span>
                    </button>
                  )}
                </div>
                <dl className="text-sm space-y-1.5">
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">Amount</dt>
                    <dd className="font-semibold font-mono-tabular text-slate-900">
                      {formatMoney(reviewCase.payment.amount_usd, reviewCase.payment.currency)}{" "}
                      {reviewCase.payment.currency}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">Recipient</dt>
                    <dd className="font-medium text-slate-900 text-right">
                      {reviewCase.payment.recipient_name}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">Destination</dt>
                    <dd className="text-slate-800 text-right">
                      {reviewCase.payment.destination_country} ·{" "}
                      <span className="font-mono text-xs">
                        {reviewCase.payment.destination_account}
                      </span>
                    </dd>
                  </div>
                  <div className="pt-1 border-t border-slate-100">
                    <dt className="text-xs text-slate-500">Stated instruction</dt>
                    <dd className="text-xs text-slate-800 mt-0.5">
                      {reviewCase.payment.stated_reason}
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Policy &amp; Outcome
                  </span>
                  <span className="text-[11px] font-mono text-slate-500">
                    {reviewCase.policy.policy_version}
                  </span>
                </div>

                {reviewCase.policy.triggered_rules.length === 0 ? (
                  <p className="text-sm text-emerald-800 font-medium">
                    No policy hold or hard-stop rule triggered under{" "}
                    {reviewCase.policy.policy_version}.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {reviewCase.policy.triggered_rules.map((r) => (
                      <li
                        key={r.rule_id}
                        className="rounded-lg bg-slate-50 border border-slate-200 p-2.5 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-slate-900">
                            {r.rule_id} · {r.title}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${
                              r.severity === "hard_stop"
                                ? "bg-red-100 text-red-800"
                                : "bg-amber-100 text-amber-900"
                            }`}
                          >
                            {r.severity === "hard_stop" ? "Hard stop" : "Review hold"}
                          </span>
                        </div>
                        <p className="text-slate-700">{r.reason}</p>
                      </li>
                    ))}
                  </ul>
                )}

                <p className="text-[11px] text-slate-500 leading-snug pt-1 border-t border-slate-100">
                  {reviewCase.policy.policy_note}
                </p>
              </div>
            </div>

            {/* Edit Payment Terms Inline Drawer (Demonstrates Material Change Invalidation) */}
            {showEditPayment && !isTerminal && (
              <div className="rounded-xl bg-white border border-slate-300 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-900">
                    Modify payment terms (tests material change control)
                  </span>
                  <span className="text-xs text-slate-500">
                    If already approved, changing amount or destination invalidates the approval.
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <label className="block space-y-1">
                    <span className="text-xs font-medium text-slate-600">Amount (USD)</span>
                    <input
                      type="number"
                      min={1}
                      value={editAmount}
                      onChange={(e) => setEditAmount(Number(e.target.value) || 0)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="text-xs font-medium text-slate-600">Destination country</span>
                    <input
                      type="text"
                      value={editCountry}
                      onChange={(e) => setEditCountry(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="text-xs font-medium text-slate-600">Destination account</span>
                    <input
                      type="text"
                      value={editAccount}
                      onChange={(e) => setEditAccount(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                    />
                  </label>
                </div>
                <input
                  type="text"
                  value={editReason}
                  onChange={(e) => setEditReason(e.target.value)}
                  placeholder="Reason for changing payment terms"
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={mutating}
                    onClick={async () => {
                      const ok = await onUpdatePaymentTerms({
                        amount_usd: editAmount,
                        destination_country: editCountry,
                        destination_account: editAccount,
                        reason: editReason,
                      });
                      if (ok) setShowEditPayment(false);
                    }}
                    className="px-4 py-2 rounded-lg bg-slate-900 text-white text-sm font-semibold cursor-pointer"
                  >
                    Save payment change
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowEditPayment(false)}
                    className="px-3 py-2 rounded-lg border border-slate-200 text-sm text-slate-600 cursor-pointer"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Next Action Callout */}
            <div className="rounded-xl bg-white border border-slate-200 p-4 flex items-start gap-3">
              <Info className="w-5 h-5 text-slate-700 shrink-0 mt-0.5" />
              <div className="space-y-0.5 text-sm">
                <div className="font-semibold text-slate-900">Next action</div>
                <p className="text-slate-700">{reviewCase.policy.next_action}</p>
                {isHardBlocked && (
                  <p className="text-xs font-medium text-red-700 pt-1">
                    Hard stop rules cannot be overridden via analyst recommendation or approver release.
                  </p>
                )}
              </div>
            </div>

            {/* Evidence Checks Grid */}
            <div className="space-y-2.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Evidence checks run before decision
              </div>
              <div className="grid grid-cols-1 gap-3">
                {/* 1. Screening check */}
                <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">
                      Screening check (v{reviewCase.evidence.screening.version})
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${screeningBadge.cls}`}
                      >
                        {screeningBadge.text}
                      </span>
                      <span
                        className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${sourceBadgeStyle(
                          reviewCase.evidence.screening.source_type
                        )}`}
                      >
                        {sourceTypeLabel(reviewCase.evidence.screening.source_type)}
                      </span>
                    </div>
                  </div>
                  <p className="text-sm text-slate-700">
                    {reviewCase.evidence.screening.summary}
                  </p>
                  <div className="text-xs text-slate-500">
                    Source: {reviewCase.evidence.screening.source_label} · Ran{" "}
                    {formatTimestamp(reviewCase.evidence.screening.checked_at)}
                  </div>
                  {reviewCase.evidence.screening.uncertainty && (
                    <div className="text-xs text-slate-600 bg-slate-50 rounded-lg px-3 py-1.5 border border-slate-200/80">
                      Uncertainty: {reviewCase.evidence.screening.uncertainty}
                    </div>
                  )}
                </div>

                {/* 2. Instruction & Market check */}
                <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">
                      Payment instruction &amp; market stress check
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${
                          reviewCase.evidence.instruction_and_market.status === "hard_stop"
                            ? "bg-red-50 text-red-800 border-red-200"
                            : "bg-slate-100 text-slate-800 border-slate-200"
                        }`}
                      >
                        {reviewCase.evidence.instruction_and_market.summary}
                      </span>
                      <span
                        className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${sourceBadgeStyle(
                          reviewCase.evidence.instruction_and_market.source_type
                        )}`}
                      >
                        {sourceTypeLabel(reviewCase.evidence.instruction_and_market.source_type)}
                      </span>
                    </div>
                  </div>
                  <div className="text-xs text-slate-500">
                    Source: {reviewCase.evidence.instruction_and_market.source_label} · Ran{" "}
                    {formatTimestamp(reviewCase.evidence.instruction_and_market.checked_at)}
                  </div>
                  {reviewCase.evidence.instruction_and_market.uncertainty && (
                    <div className="text-xs text-slate-600 bg-slate-50 rounded-lg px-3 py-1.5 border border-slate-200/80">
                      Uncertainty: {reviewCase.evidence.instruction_and_market.uncertainty}
                    </div>
                  )}
                </div>

                {/* 3. Destination Bank Account Verification (when bank-change check is present) */}
                {reviewCase.evidence.bank_verification && (() => {
                  const bv = reviewCase.evidence.bank_verification;
                  const bvBadge = bankVerificationBadge(bv.status);
                  const needsBankCallback =
                    (bv.status === "not_verified" || bv.status === "verification_failed") &&
                    !isTerminal;
                  const bvHistory = reviewCase.evidence.bank_verification_history ?? [];
                  return (
                    <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                          <Landmark className="w-4 h-4 text-slate-600" />
                          <span>Destination Bank Account Verification (v{bv.version})</span>
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${bvBadge.cls}`}
                          >
                            {bvBadge.text} ({bv.status})
                          </span>
                          <span
                            className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${sourceBadgeStyle(
                              bv.source_type
                            )}`}
                          >
                            {sourceTypeLabel(bv.source_type)}
                          </span>
                        </div>
                      </div>

                      <div className="text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 font-mono">
                        Prior: {bv.prior_destination_account} → Submitted: {bv.submitted_destination_account}
                      </div>

                      <p className="text-sm text-slate-700">{bv.summary}</p>
                      <div className="text-xs text-slate-500">
                        Source: {bv.source_label} · Checked {formatTimestamp(bv.checked_at)}
                        {bv.verified_by ? ` · Verified by ${bv.verified_by}` : ""}
                      </div>

                      {needsBankCallback && (
                        <div className="rounded-xl bg-amber-50/70 border border-amber-300 p-3.5 space-y-2.5">
                          <div className="text-xs font-semibold text-amber-950">
                            Out-of-band supplier bank callback (records v{bv.version + 1} verified evidence)
                          </div>
                          <input
                            type="text"
                            aria-label="Out-of-band bank verification note"
                            value={bankVerifyNote}
                            onChange={(e) => {
                              setBankVerifyNote(e.target.value);
                              if (bankVerifyError) setBankVerifyError(null);
                            }}
                            placeholder="Document phone/callback verification details..."
                            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900"
                          />
                          {bankVerifyError && (
                            <p className="text-xs text-red-700 font-medium">{bankVerifyError}</p>
                          )}
                          <button
                            type="button"
                            disabled={mutating}
                            onClick={async () => {
                              setBankVerifyError(null);
                              if (!bankVerifyNote.trim()) {
                                setBankVerifyError("Please enter a callback verification note.");
                                return;
                              }
                              await onVerifyBankChange(activeActor.actor_id, bankVerifyNote.trim());
                            }}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Complete out-of-band bank callback (v{bv.version + 1})</span>
                          </button>
                        </div>
                      )}

                      {bvHistory.length > 1 && (
                        <div className="pt-2 border-t border-slate-100 space-y-1.5">
                          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                            Prior bank-verification states (preserved)
                          </div>
                          <ul className="space-y-1">
                            {bvHistory.slice(0, -1).map((prev) => (
                              <li
                                key={prev.version}
                                className="text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700"
                              >
                                <strong>v{prev.version} ({prev.status}):</strong> {prev.summary}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>
            </div>
          </section>

          {/* Reviewer Decision & Signature Stale-Approval Control Panel */}
          <section
            aria-label="Reviewer workflow and dispatch"
            className="soft-card p-6 space-y-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-slate-900">
                  Reviewer Decision &amp; Simulated Release
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Roles are simulated for this demo; dual-control separation and approval binding are enforced on the backend API.
                </p>
              </div>

              <label className="flex items-center gap-2 text-sm">
                <UserCheck className="w-4 h-4 text-slate-500" />
                <span className="text-xs font-medium text-slate-600">Acting as:</span>
                <select
                  aria-label="Select simulated reviewer persona"
                  value={activeActor.actor_id}
                  onChange={(e) => setSelectedActorId(e.target.value)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-sm font-medium text-slate-900"
                >
                  {actors.map((actor) => (
                    <option key={actor.actor_id} value={actor.actor_id}>
                      {actor.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {/* Dual-Control State Summary */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
                <div className="font-semibold text-slate-600">1. Release recommendation</div>
                {reviewCase.active_recommendation ? (
                  <div className="mt-1 text-slate-900">
                    <strong>{reviewCase.active_recommendation.actor_name}</strong> recommended release{" "}
                    <span className="text-slate-500">
                      ({formatTimestamp(reviewCase.active_recommendation.timestamp)})
                    </span>
                  </div>
                ) : (
                  <div className="mt-1 text-slate-500">None active yet.</div>
                )}
              </div>

              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
                <div className="font-semibold text-slate-600">2. Second-person authorization</div>
                {reviewCase.active_approval ? (
                  <div className="mt-1 text-emerald-800">
                    <strong>{reviewCase.active_approval.actor_name}</strong> approved{" "}
                    <span className="text-emerald-700">
                      (Bound to ${reviewCase.active_approval.bound_snapshot.amount_usd.toLocaleString("en-US")}, screening v{reviewCase.active_approval.bound_snapshot.screening_version})
                    </span>
                  </div>
                ) : (
                  <div className="mt-1 text-slate-500">
                    {reviewCase.requires_fresh_approval
                      ? "Prior approval invalidated — fresh approval needed."
                      : "Waiting for a separate approver."}
                  </div>
                )}
              </div>
            </div>

            {isSameActorRecommender &&
              reviewCase.status === "PENDING_APPROVAL" &&
              !isTerminal && (
                <div className="rounded-xl bg-sky-50 border border-sky-200 px-3.5 py-2.5 text-xs text-sky-900">
                  <strong>{activeActor.name}</strong> recorded the recommendation on this step. Switch{" "}
                  <strong>Acting as</strong> to <strong>David Okafor · Senior Approver</strong> to authorize release (clicking Approve as {activeActor.name} is rejected by the backend).
                </div>
              )}

            {!isTerminal && (
              <div className="space-y-3">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-slate-700">
                    Written review note (required for any decision)
                  </span>
                  <textarea
                    rows={2}
                    aria-label="Written review note"
                    value={reasonText}
                    onChange={(e) => {
                      setReasonText(e.target.value);
                      if (localValidationError) setLocalValidationError(null);
                    }}
                    placeholder="e.g., Reviewed supporting vendor engagement letter and ownership structure..."
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm bg-white focus:border-slate-900 focus:outline-none"
                  />
                </label>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={mutating}
                    onClick={() => submitDisposition("request_evidence")}
                    className="px-3.5 py-2 rounded-xl border border-slate-300 bg-white text-slate-800 text-sm font-medium hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
                  >
                    Request evidence
                  </button>

                  <button
                    type="button"
                    disabled={mutating}
                    onClick={() => submitDisposition("reject_payment")}
                    className="px-3.5 py-2 rounded-xl border border-red-300 bg-red-50 text-red-800 text-sm font-semibold hover:bg-red-100 disabled:opacity-60 cursor-pointer"
                  >
                    Reject payment
                  </button>

                  {!isHardBlocked && (
                    <>
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => submitDisposition("recommend_release")}
                        className="px-3.5 py-2 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                      >
                        Recommend release
                      </button>

                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => submitDisposition("approve_release")}
                        className="px-3.5 py-2 rounded-xl bg-emerald-700 text-white text-sm font-semibold hover:bg-emerald-800 disabled:opacity-60 cursor-pointer"
                      >
                        Approve release
                      </button>
                    </>
                  )}
                </div>
              </div>
            )}

            {/* Signature Stale-Approval Trigger + Simulated Dispatch Controls */}
            <div className="pt-4 border-t border-slate-200 flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2.5">
                {!isTerminal && !hasMultipleScreeningVersions && (
                  <button
                    type="button"
                    disabled={mutating}
                    onClick={onSimulateScreeningV2}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-xl border border-amber-400 bg-amber-50 text-amber-950 text-sm font-semibold hover:bg-amber-100 disabled:opacity-60 cursor-pointer"
                  >
                    <AlertTriangle className="w-4 h-4 text-amber-700" />
                    <span>Simulate new screening result</span>
                  </button>
                )}

                {canAttemptDispatch && (
                  <button
                    type="button"
                    disabled={mutating}
                    onClick={() => onDispatch(activeActor.actor_id)}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 disabled:opacity-60 cursor-pointer"
                  >
                    <Send className="w-4 h-4" />
                    <span>Record simulated dispatch</span>
                  </button>
                )}
              </div>

              {reviewCase.dispatch_record && (
                <div className="text-xs font-medium text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2">
                  Dispatch ID:{" "}
                  <span className="font-mono">{reviewCase.dispatch_record.dispatch_id}</span> ·{" "}
                  {reviewCase.funds_status_label}
                </div>
              )}
            </div>
          </section>

          {/* Plain-Language Receipt First + Collapsible SHA-256 Details */}
          <section aria-label="Case receipt" className="soft-card p-6 space-y-4">
            <div className="flex items-center gap-2">
              <FileText className="w-4 h-4 text-slate-600" />
              <h2 className="text-base font-bold text-slate-900">
                Plain-Language Decision Receipt
              </h2>
            </div>

            <p className="text-sm text-slate-700 leading-relaxed bg-slate-50 border border-slate-200 rounded-xl p-4">
              {reviewCase.receipt.plain_language_summary}
            </p>

            <div>
              <button
                type="button"
                onClick={() => setShowTechDigest((v) => !v)}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 cursor-pointer"
              >
                <span>Technical verification digest (SHA-256)</span>
                {showTechDigest ? (
                  <ChevronUp className="w-3.5 h-3.5" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5" />
                )}
              </button>

              {showTechDigest && (
                <div className="mt-2.5 rounded-xl bg-slate-900 text-slate-100 p-4 text-xs space-y-2">
                  <div className="text-slate-400">SHA-256 case state digest</div>
                  <div className="font-mono break-all text-emerald-300">
                    {reviewCase.receipt.sha256_case_digest}
                  </div>
                  <p className="text-slate-400 leading-relaxed">
                    {reviewCase.receipt.verification_note}
                  </p>
                </div>
              )}
            </div>
          </section>

          {/* Chronological Case Timeline */}
          <section aria-label="Case timeline" className="soft-card p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <History className="w-4 h-4 text-slate-600" />
                <h2 className="text-base font-bold text-slate-900">
                  Chronological Case Timeline
                </h2>
              </div>
              <span className="text-xs text-slate-500">
                {reviewCase.timeline.length} recorded{" "}
                {reviewCase.timeline.length === 1 ? "event" : "events"}
              </span>
            </div>

            <ol className="space-y-3">
              {reviewCase.timeline.map((ev, idx) => (
                <li
                  key={ev.event_id}
                  className={`rounded-xl border p-3.5 text-sm space-y-1 ${
                    ev.valid_for_release === false ||
                    ev.action === "SCREENING_RESULT_UPDATED" ||
                    ev.action === "PAYMENT_TERMS_UPDATED"
                      ? "bg-amber-50/70 border-amber-200"
                      : ev.action === "SIMULATED_DISPATCH_RECORDED"
                      ? "bg-emerald-50/70 border-emerald-200"
                      : "bg-slate-50 border-slate-200"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {idx + 1}. {ev.action_label || timelineActionLabel(ev.action)}
                    </span>
                    <div className="flex items-center gap-2">
                      {ev.valid_for_release === false && (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-900 border border-amber-300">
                          No longer valid for release
                        </span>
                      )}
                      <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                        <Clock className="w-3 h-3" />
                        {formatTimestamp(ev.timestamp)}
                      </span>
                    </div>
                  </div>
                  <p className="text-xs text-slate-700">{ev.reason}</p>
                  <div className="flex flex-wrap gap-2 text-[11px] text-slate-500 pt-0.5">
                    <span>
                      Actor: <strong>{ev.actor_name}</strong>
                    </span>
                    <span>·</span>
                    <span>
                      Policy {ev.policy_version} · Ownership v{ev.evidence_versions.ownership} ·
                      Screening v{ev.evidence_versions.screening}
                      {ev.evidence_versions.bank_verification !== undefined
                        ? ` · Bank v${ev.evidence_versions.bank_verification}`
                        : ""}
                    </span>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </div>

        {/* RIGHT COLUMN (5 cols): Ownership Evidence Alongside Decision on Desktop, Below on Mobile */}
        <aside aria-label="Ownership evidence" className="lg:col-span-5 space-y-6">
          <section className="soft-card p-6 space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Ownership Evidence (v{reviewCase.evidence.ownership.version})
                </div>
                <h2 className="text-lg font-bold text-slate-900 mt-0.5">
                  Who Owns This Recipient?
                </h2>
              </div>

              <span
                className={`text-[11px] font-medium px-2.5 py-0.5 rounded-full border ${sourceBadgeStyle(
                  reviewCase.evidence.ownership.source_type
                )}`}
              >
                {sourceTypeLabel(reviewCase.evidence.ownership.source_type)}
              </span>
            </div>

            {/* Ownership Timeout / Incomplete Check Handling */}
            {reviewCase.evidence.ownership.status === "check_failed" ? (
              <div className="rounded-xl border-2 border-amber-400 bg-amber-50 p-4 space-y-3">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
                  <div className="space-y-1">
                    <div className="text-sm font-bold text-amber-950">
                      Ownership lookup timed out — Payment held
                    </div>
                    <p className="text-xs text-amber-900">
                      {reviewCase.evidence.ownership.summary}
                    </p>
                    {reviewCase.evidence.ownership.uncertainty && (
                      <p className="text-xs text-slate-700">
                        {reviewCase.evidence.ownership.uncertainty}
                      </p>
                    )}
                    <div className="text-[11px] text-slate-600">
                      Failed check recorded {formatTimestamp(reviewCase.evidence.ownership.checked_at)}
                    </div>
                  </div>
                </div>

                {!isTerminal && (
                  <button
                    type="button"
                    disabled={mutating}
                    onClick={onRetryVerification}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                  >
                    <RefreshCw className={`w-4 h-4 ${mutating ? "animate-spin" : ""}`} />
                    <span>Retry verification</span>
                  </button>
                )}
              </div>
            ) : (
              <>
                {/* Reconciled Count Pill */}
                <div className="rounded-xl bg-slate-900 text-white px-4 py-3 flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold">
                    {reviewCase.evidence.ownership.reconciled_label}
                  </span>
                  <span className="text-xs text-slate-300">
                    Checked {formatTimestamp(reviewCase.evidence.ownership.checked_at)}
                  </span>
                </div>

                <p className="text-sm text-slate-700 leading-relaxed">
                  {reviewCase.evidence.ownership.summary}
                </p>

                {/* Explicit Top-Entity vs Natural-Person UBO Disclosure */}
                {reviewCase.evidence.ownership.top_displayed_entity && (
                  <div className="rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950 space-y-1">
                    <div className="font-bold">
                      Top displayed entity:{" "}
                      {reviewCase.evidence.ownership.top_displayed_entity.legal_name} (
                      {reviewCase.evidence.ownership.top_displayed_entity.jurisdiction})
                    </div>
                    <p>{reviewCase.evidence.ownership.top_displayed_entity.disclosure}</p>
                    <div className="text-amber-800 font-medium">
                      Upstream owner status:{" "}
                      {reviewCase.evidence.ownership.top_displayed_entity.upstream_owner_status}
                    </div>
                  </div>
                )}

                {/* Structured Ownership Chain Cards + Link Percentages */}
                <div className="space-y-2">
                  {reviewCase.evidence.ownership.chain_nodes.map((node, idx) => {
                    const linkBelow = reviewCase.evidence.ownership.links.find(
                      (l) => l.from_id === node.entity_id
                    );
                    const isTop = node.role === "TOP_DISPLAYED_ENTITY";
                    const isTarget = node.role === "RECIPIENT";
                    return (
                      <div key={node.entity_id} className="space-y-2">
                        <div
                          className={`rounded-xl border p-3.5 ${
                            isTarget
                              ? "bg-slate-900 text-white border-slate-900"
                              : isTop
                              ? "bg-amber-50/70 border-amber-300"
                              : "bg-slate-50 border-slate-200"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <div
                                className={`text-[11px] font-semibold uppercase tracking-wider ${
                                  isTarget
                                    ? "text-slate-300"
                                    : isTop
                                    ? "text-amber-800"
                                    : "text-slate-500"
                                }`}
                              >
                                {node.role_label}
                              </div>
                              <div
                                className={`text-sm font-bold mt-0.5 ${
                                  isTarget ? "text-white" : "text-slate-900"
                                }`}
                              >
                                {node.legal_name}
                              </div>
                            </div>
                            <span
                              className={`text-[11px] font-mono px-2 py-0.5 rounded ${
                                isTarget
                                  ? "bg-slate-800 text-slate-200"
                                  : "bg-white border border-slate-200 text-slate-600"
                              }`}
                            >
                              {node.entity_id}
                            </span>
                          </div>
                          <div
                            className={`text-xs mt-1.5 flex flex-wrap gap-3 ${
                              isTarget ? "text-slate-300" : "text-slate-600"
                            }`}
                          >
                            <span>Jurisdiction: {node.jurisdiction}</span>
                            <span>Registered: {node.age_months} mo</span>
                            {isTop && (
                              <span className="font-semibold text-amber-900">
                                Verified natural-person UBO: No
                              </span>
                            )}
                          </div>
                        </div>

                        {idx < reviewCase.evidence.ownership.chain_nodes.length - 1 &&
                          linkBelow && (
                            <div className="flex items-center justify-center gap-2 text-xs text-slate-600 py-0.5">
                              <ArrowDown className="w-3.5 h-3.5 text-slate-400" />
                              <span className="px-2.5 py-0.5 rounded-full bg-slate-100 border border-slate-200 font-semibold font-mono-tabular text-slate-800">
                                Holds {linkBelow.ownership_pct}%
                              </span>
                              <span className="text-[11px] text-slate-500">
                                ({linkBelow.verified ? "Registry fixture link" : "Unverified upstream link"})
                              </span>
                            </div>
                          )}
                      </div>
                    );
                  })}
                </div>

                {/* Optional Economic-Interest Calculation — Explicitly Separated */}
                {reviewCase.evidence.ownership.optional_economic_interest &&
                  reviewCase.evidence.ownership.optional_economic_interest.estimated_pct !== null && (
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-700">
                        Optional economic-interest calculation
                      </span>
                      <span className="font-bold font-mono-tabular text-slate-900">
                        {reviewCase.evidence.ownership.optional_economic_interest.estimated_pct}%
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-600">
                      {reviewCase.evidence.ownership.optional_economic_interest.formula}
                    </div>
                    <p className="text-[11px] text-slate-500">
                      {reviewCase.evidence.ownership.optional_economic_interest.label}
                    </p>
                  </div>
                )}

                {reviewCase.evidence.ownership.uncertainty && (
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs text-slate-600">
                    <strong>Uncertainty &amp; gaps:</strong>{" "}
                    {reviewCase.evidence.ownership.uncertainty}
                  </div>
                )}
              </>
            )}

            {/* Preserved Ownership Check History (e.g., Timeout preserved after Retry) */}
            {reviewCase.evidence.ownership_history.length > 1 && (
              <div className="pt-3 border-t border-slate-200 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Prior ownership attempts (preserved)
                </div>
                <ul className="space-y-2">
                  {reviewCase.evidence.ownership_history
                    .slice(0, -1)
                    .map((prev) => (
                      <li
                        key={prev.version}
                        className="rounded-lg border border-amber-200 bg-amber-50/60 p-2.5 text-xs text-amber-950"
                      >
                        <div className="font-semibold">
                          Attempt v{prev.version}:{" "}
                          {prev.status === "check_failed" ? "Timed out / incomplete" : "Completed"}
                        </div>
                        <p className="mt-0.5 text-amber-900">{prev.summary}</p>
                        <div className="text-[11px] text-slate-600 mt-0.5">
                          Recorded {formatTimestamp(prev.checked_at)}
                        </div>
                      </li>
                    ))}
                </ul>
              </div>
            )}
          </section>
        </aside>
      </div>
    </div>
  );
}
