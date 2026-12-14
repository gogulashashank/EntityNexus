import { useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  BarChart3,
  ClipboardCheck,
  Download,
  FileSearch,
  Filter,
  FlaskConical,
  Info,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  TrendingUp,
  Upload,
  UserCheck,
  X,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  PolicyLabCaseComparison,
  PolicyLabReplayResponse,
  PolicyLabRuleConfig,
  PolicyLabSampleEvalResponse,
  ReviewActor,
} from "../types";

interface PolicyLabViewProps {
  replay: PolicyLabReplayResponse | null;
  selectedCase: PolicyLabCaseComparison | null;
  sampleEval: PolicyLabSampleEvalResponse | null;
  capacityInput: number;
  policyBConfig: PolicyLabRuleConfig;
  loading: boolean;
  mutating: boolean;
  caseLoading: boolean;
  escalatingPaymentId: string | null;
  errorMessage: string | null;
  onDismissError: () => void;
  onChangeCapacity: (nextCapacity: number) => void;
  onChangePolicyBConfig: (nextCfg: PolicyLabRuleConfig, immediate?: boolean) => void;
  onRunComparison: (capacity: number) => void;
  onInspectPayment: (paymentId: string) => void;
  onSendToWorkbench: (paymentId: string) => void;
  onCloseCase: () => void;
  onRecordDecision: (
    outcome: "approve_sandbox" | "request_revision" | "keep_baseline",
    rationale: string,
    reviewerId: string
  ) => Promise<boolean>;
  onActivatePolicyB: (decisionId: string, actorId: string) => Promise<boolean>;
  onRevertPolicyA: (actorId: string) => Promise<boolean>;
  onEvaluateSample: (override?: {
    amount_usd?: number;
    bank_change_verification_status?: string;
    supplier_name?: string;
  }) => void;
  onUploadCustomCsv: (csvText: string, batchName: string) => Promise<boolean>;
  onLoadMarketplacePreset: () => void;
  onClearCustomCsv: () => void;
  csvTemplateUrl: string;
}

const DEFAULT_RULE_CONFIG: PolicyLabRuleConfig = {
  bank_change_min_amount_usd: 0,
  always_hold_failed_verification: true,
  large_payment_threshold_usd: 100_000,
  ownership_min_intermediaries: 3,
};

const TUNING_PRESETS: Array<{
  id: string;
  label: string;
  description: string;
  config: PolicyLabRuleConfig;
}> = [
  {
    id: "strict_bank",
    label: "Strict Bank-Change ($0 floor)",
    description: "Default Policy B",
    config: DEFAULT_RULE_CONFIG,
  },
  {
    id: "fit_100",
    label: "Fit 100-Review Capacity",
    description: "$25k bank floor · $125k large cap",
    config: {
      bank_change_min_amount_usd: 25_000,
      always_hold_failed_verification: true,
      large_payment_threshold_usd: 125_000,
      ownership_min_intermediaries: 3,
    },
  },
  {
    id: "tighten_all",
    label: "Tighten All Controls",
    description: "$75k large · 2+ intermediaries",
    config: {
      bank_change_min_amount_usd: 0,
      always_hold_failed_verification: true,
      large_payment_threshold_usd: 75_000,
      ownership_min_intermediaries: 2,
    },
  },
];

function configsEqual(a: PolicyLabRuleConfig, b: PolicyLabRuleConfig): boolean {
  return (
    a.bank_change_min_amount_usd === b.bank_change_min_amount_usd &&
    a.always_hold_failed_verification === b.always_hold_failed_verification &&
    a.large_payment_threshold_usd === b.large_payment_threshold_usd &&
    a.ownership_min_intermediaries === b.ownership_min_intermediaries
  );
}

type FilterKey =
  | "all"
  | "allowed_to_held"
  | "held_to_allowed"
  | "scripted_high_risk"
  | "legitimate_newly_held"
  | "verification_failed"
  | "not_verified";

function formatUsd(amount: number) {
  return `$${amount.toLocaleString("en-US", {
    minimumFractionDigits: amount % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatTs(iso: string | null | undefined) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function escapeCsvCell(value: unknown): string {
  const raw = value === null || value === undefined ? "" : String(value);
  const safe = /^[=+\-@]/.test(raw) ? `'${raw}` : raw;
  if (/[",\n\r]/.test(safe)) {
    return `"${safe.replace(/"/g, '""')}"`;
  }
  return safe;
}

function triggerDownload(filename: string, content: string, mimeType: string) {
  if (typeof window === "undefined") return;
  const blob = new Blob([content], { type: mimeType });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
}

function formatUtcTimestamp(ts: string | null | undefined): string {
  if (!ts) return "Not checked yet";
  return ts.replace("T", " ").replace("+00:00", " UTC");
}

function verificationBadge(status: string) {
  switch (status) {
    case "verification_failed":
      return {
        label: "Verification failed",
        cls: "bg-red-50 text-red-900 border-red-300",
      };
    case "not_verified":
      return {
        label: "Not verified",
        cls: "bg-amber-50 text-amber-900 border-amber-300",
      };
    case "verified":
      return {
        label: "Independently verified",
        cls: "bg-emerald-50 text-emerald-800 border-emerald-200",
      };
    default:
      return {
        label: "Unchanged account",
        cls: "bg-slate-100 text-slate-700 border-slate-200",
      };
  }
}

export function PolicyLabView({
  replay,
  selectedCase,
  sampleEval,
  capacityInput,
  policyBConfig,
  loading,
  mutating,
  caseLoading,
  escalatingPaymentId,
  errorMessage,
  onDismissError,
  onChangeCapacity,
  onChangePolicyBConfig,
  onRunComparison,
  onInspectPayment,
  onSendToWorkbench,
  onCloseCase,
  onRecordDecision,
  onActivatePolicyB,
  onRevertPolicyA,
  onEvaluateSample,
  onUploadCustomCsv,
  onLoadMarketplacePreset,
  onClearCustomCsv,
  csvTemplateUrl,
}: PolicyLabViewProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [activeFilter, setActiveFilter] = useState<FilterKey>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Decision recording form state
  const [decisionOutcome, setDecisionOutcome] = useState<
    "approve_sandbox" | "request_revision" | "keep_baseline"
  >("approve_sandbox");
  const [reviewerId, setReviewerId] = useState<string>("approver_david");
  const [rationale, setRationale] = useState<string>("");
  const [formError, setFormError] = useState<string | null>(null);

  const changedPayments = replay?.changed_payments ?? [];

  const filterCounts = useMemo(() => {
    return {
      all: changedPayments.length,
      allowed_to_held: changedPayments.filter((c) => c.change_type === "allowed_to_held").length,
      held_to_allowed: changedPayments.filter((c) => c.change_type === "held_to_allowed").length,
      scripted_high_risk: changedPayments.filter(
        (c) => c.change_type === "allowed_to_held" && c.risk_class === "scripted_high_risk"
      ).length,
      legitimate_newly_held: changedPayments.filter(
        (c) => c.change_type === "allowed_to_held" && c.risk_class !== "scripted_high_risk"
      ).length,
      verification_failed: changedPayments.filter(
        (c) => c.bank_change_verification_status === "verification_failed"
      ).length,
      not_verified: changedPayments.filter(
        (c) => c.bank_change_verification_status === "not_verified"
      ).length,
    };
  }, [changedPayments]);

  const filteredPayments = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return changedPayments.filter((c) => {
      if (activeFilter === "allowed_to_held" && c.change_type !== "allowed_to_held") return false;
      if (activeFilter === "held_to_allowed" && c.change_type !== "held_to_allowed") return false;
      if (
        activeFilter === "scripted_high_risk" &&
        (c.change_type !== "allowed_to_held" || c.risk_class !== "scripted_high_risk")
      )
        return false;
      if (
        activeFilter === "legitimate_newly_held" &&
        (c.change_type !== "allowed_to_held" || c.risk_class === "scripted_high_risk")
      )
        return false;
      if (
        activeFilter === "verification_failed" &&
        c.bank_change_verification_status !== "verification_failed"
      )
        return false;
      if (
        activeFilter === "not_verified" &&
        c.bank_change_verification_status !== "not_verified"
      )
        return false;

      if (q) {
        const hay =
          `${c.payment_id} ${c.supplier_name} ${c.supplier_id} ${c.destination_country}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [changedPayments, activeFilter, searchQuery]);

  if (loading && !replay) {
    return (
      <div className="soft-card p-8 flex items-center gap-3 text-slate-600">
        <RefreshCw className="w-5 h-5 animate-spin text-slate-500" />
        <span>Running deterministic replay across 1,000 synthetic supplier payments...</span>
      </div>
    );
  }

  if (!replay) {
    return (
      <div className="soft-card p-8 space-y-4">
        <p className="text-slate-700 font-medium">
          Policy comparison replay could not be loaded.
        </p>
        {errorMessage && (
          <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-900">
            {errorMessage}
          </div>
        )}
        <button
          type="button"
          onClick={() => onRunComparison(capacityInput)}
          className="px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold cursor-pointer"
        >
          Run policy comparison
        </button>
      </div>
    );
  }

  const { summary, lab_state: labState } = replay;
  const activeSandbox = labState.active_sandbox_policy;
  const decisions = labState.decision_history ?? [];
  const actors: ReviewActor[] = Object.values(labState.actors ?? {});
  const latestApprovedDecision = decisions.find((d) => d.outcome === "approve_sandbox");

  const handleSaveDecision = async () => {
    setFormError(null);
    if (!rationale.trim()) {
      setFormError("Please enter a short rationale before saving a policy decision.");
      return;
    }
    const ok = await onRecordDecision(decisionOutcome, rationale.trim(), reviewerId);
    if (ok) {
      setRationale("");
    }
  };

  return (
    <div className="space-y-6">
      {/* Error Banner */}
      {(errorMessage || formError) && (
        <div
          role="alert"
          className="rounded-xl border border-red-300 bg-red-50 px-4 py-3 flex items-start justify-between gap-3 text-sm text-red-900"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Could not complete request</div>
              <p className="mt-0.5">{formError || errorMessage}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              setFormError(null);
              onDismissError();
            }}
            className="text-xs font-semibold text-red-700 hover:underline cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Replay Controls & Policy A vs Policy B Definition */}
      <section aria-label="Policy comparison setup" className="soft-card p-6 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-600">
                <FlaskConical className="w-4 h-4 text-slate-700" />
                Deterministic Batch Replay ({summary.batch_size.toLocaleString("en-US")} payments)
              </span>
              <span className="inline-flex items-center rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                {replay.synthetic_notice}
              </span>
              <span className="text-xs font-mono text-slate-500">
                Dataset {replay.dataset_version}
              </span>
            </div>
            <p className="text-sm text-slate-600 max-w-3xl">
              Compare current baseline supplier payment rules against adding a hold when a supplier’s destination bank account changes without independent verification.
            </p>
          </div>

          {/* Primary Replay Action + Editable Capacity */}
          <div className="flex flex-wrap items-end gap-3">
            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-700 flex items-center gap-1">
                <SlidersHorizontal className="w-3.5 h-3.5 text-slate-500" />
                Review team capacity
              </span>
              <div className="flex items-center gap-1.5">
                <input
                  type="number"
                  min={1}
                  max={1000}
                  aria-label="Review team capacity for this batch"
                  value={capacityInput}
                  onChange={(e) => {
                    const v = Math.max(1, Math.min(1000, Number(e.target.value) || 1));
                    onChangeCapacity(v);
                  }}
                  className="w-24 px-3 py-2 rounded-xl border border-slate-300 text-sm font-mono-tabular bg-white"
                />
                {[80, 100, 120, 150].map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => onChangeCapacity(preset)}
                    className={`px-2.5 py-2 rounded-lg text-xs font-semibold border cursor-pointer ${
                      capacityInput === preset
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    {preset}
                  </button>
                ))}
              </div>
            </label>

            <button
              type="button"
              disabled={loading}
              onClick={() => onRunComparison(capacityInput)}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 disabled:opacity-60 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
            >
              <Play className="w-4 h-4 fill-current" />
              <span>{loading ? "Running..." : "Run policy comparison"}</span>
            </button>
          </div>
        </div>

        {/* Policy A vs Policy B Rule Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-bold text-slate-900">
                {replay.policies.policy_a_baseline.policy_name}
              </span>
              <span className="text-xs font-mono text-slate-500">
                {replay.policies.policy_a_baseline.policy_version}
              </span>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              {replay.policies.policy_a_baseline.summary}
            </p>
          </div>

          <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-bold text-slate-900">
                {replay.policies.policy_b_proposed.policy_name}
              </span>
              <span className="text-xs font-mono text-indigo-700 font-semibold">
                {replay.policies.policy_b_proposed.policy_version}
              </span>
            </div>
            <p className="text-xs text-slate-700 leading-relaxed">
              {replay.policies.policy_b_proposed.summary}
            </p>
          </div>
        </div>

        {/* Live Policy B Rule Tuning Controls */}
        <div
          aria-label="Live Policy B rule tuning"
          className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 sm:p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <SlidersHorizontal className="w-4 h-4 text-indigo-600" />
                <span className="text-sm font-bold text-slate-900">
                  Live Rule Tuning (Policy B vs. Fixed Policy A)
                </span>
                {!configsEqual(policyBConfig, DEFAULT_RULE_CONFIG) && (
                  <span className="inline-flex items-center rounded-full bg-indigo-100 border border-indigo-300 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-900">
                    Tuned Rules Active
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-600">
                Adjust Policy B thresholds to see how many payments move into or out of manual review and whether your team stays within capacity.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {TUNING_PRESETS.map((preset) => {
                const isActivePreset = configsEqual(policyBConfig, preset.config);
                return (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => onChangePolicyBConfig(preset.config, true)}
                    title={preset.description}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition cursor-pointer ${
                      isActivePreset
                        ? "bg-indigo-600 text-white border-indigo-600"
                        : "bg-white text-slate-700 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
              {!configsEqual(policyBConfig, DEFAULT_RULE_CONFIG) && (
                <button
                  type="button"
                  onClick={() => onChangePolicyBConfig(DEFAULT_RULE_CONFIG, true)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Reset</span>
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {/* Control 1 & 2: Bank-Change Floor + Verification Failed Override */}
            <div className="rounded-xl bg-white border border-slate-200 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="tune-bank-floor"
                  className="text-xs font-semibold text-slate-800"
                >
                  Unverified bank-change floor (VF-BNK-01)
                </label>
                <span className="font-mono-tabular text-xs font-bold text-indigo-700">
                  {policyBConfig.bank_change_min_amount_usd === 0
                    ? "$0 (all)"
                    : `${formatUsd(policyBConfig.bank_change_min_amount_usd)}+`}
                </span>
              </div>
              <input
                id="tune-bank-floor"
                type="range"
                min={0}
                max={100_000}
                step={5_000}
                value={policyBConfig.bank_change_min_amount_usd}
                onChange={(e) =>
                  onChangePolicyBConfig({
                    ...policyBConfig,
                    bank_change_min_amount_usd: Number(e.target.value),
                  })
                }
                className="w-full accent-indigo-600 cursor-pointer"
              />
              <label className="flex items-start gap-2 text-[11px] text-slate-600 cursor-pointer pt-0.5">
                <input
                  type="checkbox"
                  checked={policyBConfig.always_hold_failed_verification}
                  onChange={(e) =>
                    onChangePolicyBConfig(
                      {
                        ...policyBConfig,
                        always_hold_failed_verification: e.target.checked,
                      },
                      true
                    )
                  }
                  className="mt-0.5 accent-indigo-600"
                />
                <span>
                  Always hold <code>verification_failed</code> checks even below floor
                </span>
              </label>
            </div>

            {/* Control 3: Large-Payment Threshold */}
            <div className="rounded-xl bg-white border border-slate-200 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="tune-large-threshold"
                  className="text-xs font-semibold text-slate-800"
                >
                  Large payment threshold (VF-BASE-LARGE-01)
                </label>
                <span className="font-mono-tabular text-xs font-bold text-indigo-700">
                  {formatUsd(policyBConfig.large_payment_threshold_usd)}
                </span>
              </div>
              <input
                id="tune-large-threshold"
                type="range"
                min={50_000}
                max={200_000}
                step={5_000}
                value={policyBConfig.large_payment_threshold_usd}
                onChange={(e) =>
                  onChangePolicyBConfig({
                    ...policyBConfig,
                    large_payment_threshold_usd: Number(e.target.value),
                  })
                }
                className="w-full accent-indigo-600 cursor-pointer"
              />
              <p className="text-[11px] text-slate-500">
                Policy A stays fixed at $100,000. Raising Policy B frees routine large invoices (Held → Allowed).
              </p>
            </div>

            {/* Control 4: Ownership Intermediary Depth */}
            <div className="rounded-xl bg-white border border-slate-200 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-800">
                  Ownership shell depth (VF-OWN-01)
                </span>
                <span className="font-mono-tabular text-xs font-bold text-indigo-700">
                  {policyBConfig.ownership_min_intermediaries}+ hops
                </span>
              </div>
              <div
                className="grid grid-cols-3 gap-1.5"
                role="group"
                aria-label="Ownership intermediary depth threshold"
              >
                {[2, 3, 4].map((hops) => {
                  const selected = policyBConfig.ownership_min_intermediaries === hops;
                  return (
                    <button
                      key={hops}
                      type="button"
                      onClick={() =>
                        onChangePolicyBConfig(
                          {
                            ...policyBConfig,
                            ownership_min_intermediaries: hops,
                          },
                          true
                        )
                      }
                      className={`px-2 py-2 rounded-lg text-xs font-semibold border transition cursor-pointer ${
                        selected
                          ? "bg-indigo-600 text-white border-indigo-600"
                          : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                      }`}
                    >
                      {hops === 3 ? "3 (base)" : `${hops}+ hops`}
                    </button>
                  );
                })}
              </div>
              <p className="text-[11px] text-slate-500">
                Applies to payments $50,000+ when corporate hierarchy has this many intermediary layers.
              </p>
            </div>
          </div>

          {/* Bring Your Own Anonymized CSV (In-Memory Replay) */}
          <div className="rounded-xl bg-white border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <Upload className="w-4 h-4 text-slate-700" />
                <span className="text-xs font-bold text-slate-900">
                  Bring Your Own Anonymized CSV (In-Memory Replay)
                </span>
                {replay.is_custom_batch && (
                  <span className="inline-flex items-center rounded-full bg-indigo-100 border border-indigo-300 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-900">
                    Active CSV: {replay.custom_batch_name || "Custom upload"} ({summary.batch_size.toLocaleString("en-US")} rows)
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-600">
                Evaluated strictly in memory; uploaded CSV rows are never written to PostgreSQL or SQLite.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                aria-label="Upload anonymized payment CSV"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const text = await file.text();
                  await onUploadCustomCsv(text, file.name);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                disabled={loading}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-slate-800 hover:bg-slate-900 hover:text-white hover:border-slate-900 disabled:opacity-60 transition cursor-pointer"
              >
                <Upload className="w-3.5 h-3.5" />
                <span>Upload CSV</span>
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={onLoadMarketplacePreset}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50/70 text-xs font-semibold text-indigo-900 hover:bg-indigo-100 disabled:opacity-60 transition cursor-pointer"
              >
                <span>Try Marketplace Payouts CSV (250 rows)</span>
              </button>
              <a
                href={csvTemplateUrl}
                download="veriflow_anonymized_template.csv"
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download CSV Template</span>
              </a>
              {replay.is_custom_batch && (
                <button
                  type="button"
                  disabled={loading}
                  onClick={onClearCustomCsv}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-300 bg-slate-900 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 transition cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Return to 1,000-Payment Synthetic Batch</span>
                </button>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Replay Results Summary Grid — Zero Hardcoded Numbers */}
      <section aria-label="Replay results summary" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* 1. Reviewed Payments Under Each Policy */}
        <div className="soft-card p-5 space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Reviewed Payments (Same {summary.batch_size.toLocaleString("en-US")}-Payment Batch)
          </div>
          <div className="flex items-baseline justify-between gap-2 pt-1">
            <div>
              <div className="text-xs text-slate-500">Policy A (Baseline)</div>
              <div className="text-2xl font-bold font-mono-tabular text-slate-900">
                {summary.policy_a.held_count}{" "}
                <span className="text-sm font-medium text-slate-500">
                  ({summary.policy_a.held_share_pct}%)
                </span>
              </div>
            </div>
            <ArrowRight className="w-4 h-4 text-slate-400 shrink-0" />
            <div className="text-right">
              <div className="text-xs text-indigo-700 font-semibold">Policy B (Proposed)</div>
              <div className="text-2xl font-bold font-mono-tabular text-indigo-900">
                {summary.policy_b.held_count}{" "}
                <span className="text-sm font-medium text-indigo-600">
                  ({summary.policy_b.held_share_pct}%)
                </span>
              </div>
            </div>
          </div>
          <p className="text-xs text-slate-500">
            Net review volume change:{" "}
            <strong className="text-slate-800">
              {summary.decision_changes.net_review_delta >= 0 ? "+" : ""}
              {summary.decision_changes.net_review_delta} reviews
            </strong>
          </p>
        </div>

        {/* 2. Decision Changes */}
        <div className="soft-card p-5 space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Decision Changes
          </div>
          <div className="grid grid-cols-2 gap-3 pt-1">
            <div className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2">
              <div className="text-[11px] font-medium text-amber-900">Allowed → Held</div>
              <div className="text-2xl font-bold font-mono-tabular text-amber-950">
                {summary.decision_changes.allowed_to_held}
              </div>
            </div>
            <div
              className={`rounded-lg border px-3 py-2 ${
                summary.decision_changes.held_to_allowed > 0
                  ? "bg-emerald-50 border-emerald-200"
                  : "bg-slate-50 border-slate-200"
              }`}
            >
              <div
                className={`text-[11px] font-medium ${
                  summary.decision_changes.held_to_allowed > 0
                    ? "text-emerald-900"
                    : "text-slate-600"
                }`}
              >
                Held → Allowed
              </div>
              <div
                className={`text-2xl font-bold font-mono-tabular ${
                  summary.decision_changes.held_to_allowed > 0
                    ? "text-emerald-950"
                    : "text-slate-900"
                }`}
              >
                {summary.decision_changes.held_to_allowed}
              </div>
            </div>
          </div>
          <p className="text-xs text-slate-500">
            Total payments whose outcome changed:{" "}
            <strong className="text-slate-800">{summary.decision_changes.total_changed}</strong>
          </p>
        </div>

        {/* 3. Scripted High-Risk & Legitimate Trade-Off */}
        <div className="soft-card p-5 space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Control Trade-Off (Policy B)
          </div>
          <div className="space-y-1.5 text-sm pt-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-600 text-xs">Scripted high-risk newly held</span>
              <span className="font-bold font-mono-tabular text-emerald-700">
                {summary.scripted_high_risk.newly_held_by_policy_b}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600 text-xs">Scripted high-risk still allowed</span>
              <span className="font-bold font-mono-tabular text-amber-800">
                {summary.scripted_high_risk.still_allowed_both}
              </span>
            </div>
            {(summary.scripted_high_risk.newly_released_by_policy_b ?? 0) > 0 && (
              <div className="flex items-center justify-between">
                <span className="text-red-700 text-xs font-medium">
                  Scripted high-risk newly released
                </span>
                <span className="font-bold font-mono-tabular text-red-700">
                  {summary.scripted_high_risk.newly_released_by_policy_b}
                </span>
              </div>
            )}
            <div className="flex items-center justify-between pt-1 border-t border-slate-100">
              <span className="text-slate-600 text-xs">Legitimate payments newly held</span>
              <span className="font-bold font-mono-tabular text-slate-900">
                {summary.legitimate_newly_held.total}{" "}
                <span className="text-[11px] font-normal text-slate-500">
                  ({summary.legitimate_newly_held.not_verified} not verified ·{" "}
                  {summary.legitimate_newly_held.verification_failed} failed
                  {(summary.legitimate_newly_held.other_rules ?? 0) > 0
                    ? ` · ${summary.legitimate_newly_held.other_rules} threshold`
                    : ""}
                  )
                </span>
              </span>
            </div>
            {(summary.legitimate_newly_allowed ?? 0) > 0 && (
              <div className="flex items-center justify-between">
                <span className="text-emerald-700 text-xs font-medium">
                  Legitimate freed from review
                </span>
                <span className="font-bold font-mono-tabular text-emerald-700">
                  {summary.legitimate_newly_allowed}
                </span>
              </div>
            )}
          </div>
          <p className="text-[11px] text-slate-500">
            Independently verified changes allowed cleanly under both:{" "}
            <strong>{summary.verified_bank_changes.allowed_both}</strong> ({summary.verified_bank_changes.held_by_baseline_rules} large held by baseline).
          </p>
        </div>

        {/* 4. Review Workload vs. Editable Capacity */}
        <div
          className={`soft-card p-5 space-y-2 border-2 ${
            summary.workload.policy_b.delta > 0
              ? "border-amber-300 bg-amber-50/40"
              : "border-emerald-200 bg-emerald-50/30"
          }`}
        >
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-600">
            Workload vs. Team Capacity
          </div>
          <div className="pt-1 space-y-1">
            <div className="text-xs text-slate-600">Policy B queue vs. {summary.workload.review_capacity} capacity:</div>
            <div
              className={`text-2xl font-bold font-mono-tabular ${
                summary.workload.policy_b.delta > 0 ? "text-amber-900" : "text-emerald-800"
              }`}
            >
              {summary.workload.policy_b.status_label}
            </div>
            <div className="text-xs text-slate-600">
              Policy A baseline: <strong>{summary.workload.policy_a.status_label}</strong>
            </div>
          </div>
          <p className="text-[11px] text-slate-600 leading-snug pt-1 border-t border-slate-200/70">
            {summary.workload.capacity_assumption}
          </p>
        </div>
      </section>

      {/* Threshold Sensitivity Frontier (Workload vs. Coverage Curve) */}
      {replay.sensitivity_frontier && (() => {
        const frontier = replay.sensitivity_frontier;
        const rec = frontier.recommended_within_capacity;
        const chartMaxY = Math.max(
          frontier.review_capacity + 20,
          ...frontier.points.map((pt) => pt.policy_b_held_count + 10)
        );
        return (
          <section
            aria-label="Threshold sensitivity frontier"
            className="soft-card p-6 space-y-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <TrendingUp className="w-4 h-4 text-indigo-700" />
                  <h2 className="text-base font-bold text-slate-900">
                    Threshold Sensitivity Frontier (Workload vs. Coverage)
                  </h2>
                </div>
                <p className="text-xs text-slate-600 max-w-3xl">
                  Deterministic sweep of the <span className="font-mono font-semibold">VF-BNK-01</span>{" "}
                  dollar floor ($0–$100k) holding your other tuned rules constant on the same{" "}
                  {summary.batch_size.toLocaleString("en-US")}-payment synthetic batch.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {rec ? (
                  <>
                    <span className="inline-flex items-center rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-xs font-semibold text-emerald-800">
                      Optimal within {frontier.review_capacity} capacity: {rec.label} floor (
                      {rec.policy_b_held_count} holds · +{rec.scripted_high_risk_newly_held} HR)
                    </span>
                    {!rec.is_current_floor && (
                      <button
                        type="button"
                        onClick={() =>
                          onChangePolicyBConfig(
                            {
                              ...policyBConfig,
                              bank_change_min_amount_usd: rec.bank_change_min_amount_usd,
                            },
                            true
                          )
                        }
                        className="px-3.5 py-1.5 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-700"
                      >
                        Apply {rec.label} floor
                      </button>
                    )}
                  </>
                ) : (
                  <span className="inline-flex items-center rounded-full bg-amber-50 border border-amber-300 px-3 py-1 text-xs font-semibold text-amber-900">
                    No bank-change floor fits within {frontier.review_capacity} capacity (baseline
                    holds {summary.policy_a.held_count})
                  </span>
                )}
              </div>
            </div>

            <div className="h-[240px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={frontier.points}
                  margin={{ top: 10, right: 20, left: 0, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis
                    dataKey="label"
                    tick={{ fontSize: 12, fill: "#475569" }}
                    axisLine={{ stroke: "#CBD5E1" }}
                  />
                  <YAxis
                    domain={[0, chartMaxY]}
                    tick={{ fontSize: 12, fill: "#475569" }}
                    axisLine={{ stroke: "#CBD5E1" }}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0F172A",
                      borderColor: "#1E293B",
                      borderRadius: "0.75rem",
                      color: "#F8FAFC",
                      fontSize: "12px",
                    }}
                    labelFormatter={(label) => `VF-BNK-01 Floor: ${label}`}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <ReferenceLine
                    y={frontier.review_capacity}
                    stroke="#DC2626"
                    strokeDasharray="4 4"
                    label={{
                      value: `Capacity (${frontier.review_capacity})`,
                      position: "insideTopRight",
                      fill: "#B91C1C",
                      fontSize: 11,
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="policy_b_held_count"
                    name="Total Policy B Queue"
                    stroke="#4F46E5"
                    strokeWidth={2.5}
                    dot={{ r: 3.5 }}
                    activeDot={{ r: 5.5 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="scripted_high_risk_newly_held"
                    name="Scripted High-Risk Newly Held"
                    stroke="#059669"
                    strokeWidth={2.2}
                    dot={{ r: 3 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="legitimate_newly_held"
                    name="Legitimate Newly Held"
                    stroke="#D97706"
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    dot={{ r: 2.5 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div className="space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Click an operating point to apply its VF-BNK-01 floor live
              </div>
              <div
                className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-9 gap-2"
                role="group"
                aria-label="Sensitivity operating points"
              >
                {frontier.points.map((pt) => {
                  const isCurrent = pt.is_current_floor;
                  return (
                    <button
                      key={pt.label}
                      type="button"
                      onClick={() =>
                        onChangePolicyBConfig(
                          {
                            ...policyBConfig,
                            bank_change_min_amount_usd: pt.bank_change_min_amount_usd,
                          },
                          true
                        )
                      }
                      className={`rounded-xl border px-2.5 py-2 text-left transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 ${
                        isCurrent
                          ? "bg-indigo-600 text-white border-indigo-600 shadow-xs"
                          : pt.within_capacity
                          ? "bg-emerald-50/70 border-emerald-200 text-slate-900 hover:bg-emerald-100/70"
                          : "bg-slate-50 border-slate-200 text-slate-800 hover:bg-slate-100"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-mono text-xs font-bold">{pt.label}</span>
                        <span
                          className={`h-2 w-2 rounded-full ${
                            isCurrent
                              ? "bg-white"
                              : pt.within_capacity
                              ? "bg-emerald-500"
                              : "bg-amber-500"
                          }`}
                        />
                      </div>
                      <div
                        className={`text-[11px] font-mono-tabular mt-0.5 ${
                          isCurrent ? "text-indigo-100" : "text-slate-700"
                        }`}
                      >
                        {pt.policy_b_held_count} holds
                      </div>
                      <div
                        className={`text-[10px] font-mono-tabular ${
                          isCurrent
                            ? "text-emerald-200"
                            : "text-emerald-700"
                        }`}
                      >
                        +{pt.scripted_high_risk_newly_held} HR
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </section>
        );
      })()}

      {/* Rule Attribution & Estimated Ops Effort */}
      {summary.rule_attribution && summary.ops_effort && (
        <section
          aria-label="Rule attribution and estimated ops effort"
          className="soft-card p-6 space-y-5"
        >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <BarChart3 className="w-4 h-4 text-slate-700" />
                <h2 className="text-base font-bold text-slate-900">
                  Rule Attribution &amp; Estimated Ops Effort
                </h2>
              </div>
              <p className="text-xs text-slate-600 max-w-3xl">
                {summary.ops_effort.assumption}
              </p>
            </div>

            <div className="grid grid-cols-3 gap-3 text-right">
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Policy A Effort
                </div>
                <div className="text-base font-bold font-mono-tabular text-slate-900">
                  {summary.ops_effort.policy_a_hours.toFixed(1)} hrs
                </div>
              </div>
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 px-3.5 py-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-700">
                  Policy B Effort
                </div>
                <div className="text-base font-bold font-mono-tabular text-indigo-950">
                  {summary.ops_effort.policy_b_hours.toFixed(1)} hrs
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Incremental Delta
                </div>
                <div className="text-base font-bold font-mono-tabular text-slate-900">
                  {summary.ops_effort.incremental_hours >= 0 ? "+" : ""}
                  {summary.ops_effort.incremental_hours.toFixed(1)} hrs
                  {summary.ops_effort.workload_multiplier !== null && (
                    <span className="text-xs font-normal text-slate-500 ml-1">
                      ({summary.ops_effort.workload_multiplier}x)
                    </span>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="overflow-x-auto border border-slate-200 rounded-xl">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 px-4">Rule</th>
                  <th className="py-2.5 px-4 text-right">Policy A Holds</th>
                  <th className="py-2.5 px-4 text-right">Policy B Holds</th>
                  <th className="py-2.5 px-4 text-right">Net Delta</th>
                  <th className="py-2.5 px-4 text-right">Est. Min / Case</th>
                  <th className="py-2.5 px-4 text-right">Net Ops Hours</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {summary.rule_attribution.map((item) => (
                  <tr key={item.rule_id} className="hover:bg-slate-50/70">
                    <td className="py-2.5 px-4">
                      <span className="font-mono font-bold text-slate-900">{item.rule_id}</span>
                      <span className="text-slate-600 ml-2">{item.title}</span>
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono-tabular text-slate-700">
                      {item.policy_a_holds}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono-tabular font-semibold text-slate-900">
                      {item.policy_b_holds}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono-tabular font-semibold">
                      <span
                        className={
                          item.net_delta_holds > 0
                            ? "text-amber-800"
                            : item.net_delta_holds < 0
                            ? "text-emerald-700"
                            : "text-slate-500"
                        }
                      >
                        {item.net_delta_holds > 0 ? "+" : ""}
                        {item.net_delta_holds}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono-tabular text-slate-600">
                      {item.est_minutes_per_case}m
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono-tabular font-semibold text-slate-900">
                      {item.net_delta_hours > 0 ? "+" : ""}
                      {item.net_delta_hours.toFixed(1)} hrs
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Case Drill-Down Side-by-Side Comparison (opens when a row or reference case is inspected) */}
      {(selectedCase || caseLoading) && (
        <section
          aria-label="Selected payment comparison"
          className="soft-card p-6 border-2 border-slate-900 space-y-5"
        >
          {caseLoading && !selectedCase ? (
            <div className="flex items-center gap-2 text-sm text-slate-600">
              <RefreshCw className="w-4 h-4 animate-spin" />
              <span>Loading case comparison...</span>
            </div>
          ) : (
            selectedCase && (
              <>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                        Case Drill-Down · {selectedCase.payment.payment_id}
                      </span>
                      <span className="inline-flex items-center rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                        {selectedCase.synthetic_notice}
                      </span>
                      <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-900 text-white">
                        {selectedCase.decision_change.summary}
                      </span>
                    </div>
                    <h2 className="text-lg font-bold text-slate-900">
                      {selectedCase.payment.supplier_name} — {formatUsd(selectedCase.payment.amount_usd)}{" "}
                      {selectedCase.payment.currency} ({selectedCase.payment.destination_country})
                    </h2>
                    <p className="text-xs text-slate-600">
                      Instruction: {selectedCase.payment.stated_reason} · Intermediary companies:{" "}
                      {selectedCase.payment.intermediary_count} · Prior account:{" "}
                      <span className="font-mono">{selectedCase.payment.prior_destination_account}</span> →
                      Submitted account:{" "}
                      <span className="font-mono">{selectedCase.payment.destination_account}</span>
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={
                        Boolean(replay.is_custom_batch) ||
                        escalatingPaymentId === selectedCase.payment.payment_id
                      }
                      title={
                        replay.is_custom_batch
                          ? "Escalation to persistent Review Workbench is disabled for in-memory custom CSV uploads to avoid persisting uploaded rows."
                          : undefined
                      }
                      onClick={() => onSendToWorkbench(selectedCase.payment.payment_id)}
                      className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
                    >
                      <span>
                        {replay.is_custom_batch
                          ? "In-Memory CSV Only"
                          : escalatingPaymentId === selectedCase.payment.payment_id
                          ? "Escalating..."
                          : selectedCase.policy_b_result.decision === "HOLD"
                          ? "Send to Review Workbench"
                          : "Open in Review Workbench"}
                      </span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={onCloseCase}
                      aria-label="Close case comparison"
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                      <span>Close</span>
                    </button>
                  </div>
                </div>

                {/* Bank Change Evidence Banner */}
                <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                        Destination Account Verification Evidence
                      </div>
                      <p className="text-sm text-slate-800 font-medium">
                        {selectedCase.payment.verification_detail}
                      </p>
                    </div>
                    <span
                      className={`text-xs font-semibold px-3 py-1 rounded-full border ${
                        verificationBadge(selectedCase.payment.bank_change_verification_status).cls
                      }`}
                    >
                      {verificationBadge(selectedCase.payment.bank_change_verification_status).label} (
                      {selectedCase.payment.bank_change_verification_status})
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-2 pt-1 border-t border-slate-200/80 text-xs">
                    <span className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-slate-200 px-2.5 py-1 text-slate-700">
                      <span className="text-slate-500">Change Request:</span>
                      <code className="font-mono font-semibold text-slate-900">
                        {selectedCase.payment.change_request_ref ?? "None"}
                      </code>
                    </span>
                    <span className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-slate-200 px-2.5 py-1 text-slate-700">
                      <span className="text-slate-500">Verification Record:</span>
                      <code className="font-mono font-semibold text-slate-900">
                        {selectedCase.payment.verification_record_id ?? "None (check not run)"}
                      </code>
                    </span>
                    <span className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-slate-200 px-2.5 py-1 text-slate-700">
                      <span className="text-slate-500">Method:</span>
                      <code className="font-mono font-semibold text-slate-900">
                        {selectedCase.payment.verification_method ?? "None"}
                      </code>
                    </span>
                    {selectedCase.payment.verification_failure_code && (
                      <span className="inline-flex items-center gap-1.5 rounded-lg bg-red-50 border border-red-200 px-2.5 py-1 text-red-900">
                        <span className="text-red-700">Failure Code:</span>
                        <code className="font-mono font-bold">
                          {selectedCase.payment.verification_failure_code}
                        </code>
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-slate-200 px-2.5 py-1 text-slate-700">
                      <span className="text-slate-500">Checked At:</span>
                      <code className="font-mono font-semibold text-slate-900">
                        {formatUtcTimestamp(selectedCase.payment.verification_checked_at)}
                      </code>
                    </span>
                  </div>
                </div>

                {/* Policy A vs Policy B Explanations */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {[selectedCase.policy_a_result, selectedCase.policy_b_result].map((pol) => {
                    const isHold = pol.decision === "HOLD";
                    return (
                      <div
                        key={pol.policy_id}
                        className={`rounded-xl border p-5 space-y-3 ${
                          isHold
                            ? "border-amber-300 bg-amber-50/40"
                            : "border-emerald-200 bg-emerald-50/40"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="text-xs font-mono text-slate-500">
                              {pol.policy_version}
                            </div>
                            <div className="text-base font-bold text-slate-900">
                              {pol.policy_name}
                            </div>
                          </div>
                          <span
                            className={`px-3 py-1 rounded-full text-xs font-bold border ${
                              isHold
                                ? "bg-amber-100 text-amber-950 border-amber-300"
                                : "bg-emerald-100 text-emerald-900 border-emerald-300"
                            }`}
                          >
                            {pol.decision_label} ({pol.decision})
                          </span>
                        </div>

                        <div className="space-y-1">
                          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                            Matched rules
                          </div>
                          {pol.matched_rules.length === 0 ? (
                            <p className="text-xs text-slate-600">
                              None — passed without triggering a hold rule.
                            </p>
                          ) : (
                            <ul className="space-y-1.5">
                              {pol.matched_rules.map((r) => (
                                <li
                                  key={r.rule_id}
                                  className="rounded-lg bg-white border border-slate-200 px-3 py-2 text-xs"
                                >
                                  <span className="font-bold text-slate-900">
                                    {r.rule_id} · {r.title}
                                  </span>{" "}
                                  <span className="font-mono text-[11px] text-slate-500">
                                    ({r.policy_version})
                                  </span>
                                  <div className="text-slate-700 mt-0.5">{r.reason}</div>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>

                        <div className="space-y-1">
                          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                            Evidence evaluated
                          </div>
                          <ul className="space-y-1 text-xs text-slate-700 bg-white border border-slate-200 rounded-lg p-3">
                            {pol.evidence_used.map((ev, idx) => (
                              <li key={`${ev.field}-${idx}`} className="space-y-0.5">
                                <div>
                                  <strong>{ev.field}:</strong> {ev.value}{" "}
                                  <span className="text-slate-500">
                                    ({ev.state} · {ev.source})
                                  </span>
                                </div>
                                {(ev.verification_record_id ||
                                  ev.verification_method ||
                                  ev.verification_failure_code ||
                                  ev.checked_at) && (
                                  <div className="text-[11px] font-mono text-slate-600 pl-2">
                                    {ev.verification_record_id && `rec:${ev.verification_record_id} · `}
                                    {ev.verification_method && `method:${ev.verification_method} · `}
                                    {ev.verification_failure_code && `err:${ev.verification_failure_code} · `}
                                    {ev.checked_at ? `checked:${formatUtcTimestamp(ev.checked_at)}` : "not yet checked"}
                                  </div>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>

                        <div className="rounded-lg bg-white border border-slate-200 p-3 text-xs space-y-1">
                          <div className="font-semibold text-slate-800">What the reviewer verifies next</div>
                          <p className="text-slate-700">{pol.next_action}</p>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Held-out Synthetic Evaluation Label Disclosure */}
                <div className="rounded-xl bg-slate-50 border border-slate-200 px-4 py-3 text-xs text-slate-600 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <strong>Held-out benchmark label (not visible to policies):</strong>{" "}
                    <code>{selectedCase.eval_label_reference.risk_class}</code> ·{" "}
                    <code>{selectedCase.eval_label_reference.scenario_tag}</code> —{" "}
                    {selectedCase.eval_label_reference.notes}
                  </span>
                </div>
              </>
            )
          )}
        </section>
      )}

      {/* Filterable Changed Decisions Table */}
      <section aria-label="Changed decisions" className="soft-card p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              Changed Decisions ({filteredPayments.length} shown of {changedPayments.length} changed)
            </h2>
            <p className="text-xs text-slate-500">
              Select any payment row to compare Policy A vs. Policy B rules, verification evidence, and next reviewer steps.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                const payload = {
                  dataset_version: replay.dataset_version,
                  replay_digest_sha256: replay.replay_digest_sha256,
                  synthetic_notice: replay.synthetic_notice,
                  policy_b_config: replay.policy_b_config ?? policyBConfig,
                  summary: replay.summary,
                  sensitivity_frontier: replay.sensitivity_frontier ?? null,
                  decision_history: replay.lab_state.decision_history,
                };
                triggerDownload(
                  `veriflow-policy-brief-${summary.policy_b.policy_version}.json`,
                  JSON.stringify(payload, null, 2),
                  "application/json;charset=utf-8"
                );
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 text-xs font-semibold hover:bg-slate-50 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Export Policy Brief (JSON)</span>
            </button>
            <button
              type="button"
              onClick={() => {
                const headers = [
                  "payment_id",
                  "supplier_id",
                  "supplier_name",
                  "amount_usd",
                  "currency",
                  "destination_country",
                  "bank_details_changed",
                  "bank_change_verification_status",
                  "change_type",
                  "policy_a_decision",
                  "policy_b_decision",
                  "policy_b_rules",
                  "risk_class",
                ];
                const rows = filteredPayments.map((r) =>
                  [
                    r.payment_id,
                    r.supplier_id,
                    r.supplier_name,
                    r.amount_usd,
                    r.currency,
                    r.destination_country,
                    r.bank_details_changed,
                    r.bank_change_verification_status,
                    r.change_type,
                    r.policy_a_decision,
                    r.policy_b_decision,
                    r.policy_b_rules.join(";"),
                    r.risk_class,
                  ]
                    .map(escapeCsvCell)
                    .join(",")
                );
                const csv = [headers.join(","), ...rows].join("\n");
                triggerDownload(
                  `veriflow-changed-payments-${summary.policy_b.policy_version}.csv`,
                  csv,
                  "text/csv;charset=utf-8"
                );
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 text-xs font-semibold hover:bg-slate-50 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Export Changed CSV</span>
            </button>
            {replay.reference_samples.verified_bank_changes[0] && (
              <button
                type="button"
                onClick={() =>
                  onInspectPayment(replay.reference_samples.verified_bank_changes[0].payment_id)
                }
                className="px-3 py-1.5 rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-900 text-xs font-medium hover:bg-emerald-100 cursor-pointer"
              >
                Sample verified change ({replay.reference_samples.verified_bank_changes[0].payment_id})
              </button>
            )}
            {replay.reference_samples.still_allowed_high_risk[0] && (
              <button
                type="button"
                onClick={() =>
                  onInspectPayment(replay.reference_samples.still_allowed_high_risk[0].payment_id)
                }
                className="px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-slate-700 text-xs font-medium hover:bg-slate-100 cursor-pointer"
              >
                Sample high-risk still allowed ({replay.reference_samples.still_allowed_high_risk[0].payment_id})
              </button>
            )}
          </div>
        </div>

        {/* Filter Chips & Search */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter changed payments">
            <Filter className="w-3.5 h-3.5 text-slate-400 mr-1" />
            {(
              [
                ["all", `All changed (${filterCounts.all})`],
                ["allowed_to_held", `Allowed → Held (${filterCounts.allowed_to_held})`],
                ["held_to_allowed", `Held → Allowed (${filterCounts.held_to_allowed})`],
                ["scripted_high_risk", `Scripted high-risk newly held (${filterCounts.scripted_high_risk})`],
                ["legitimate_newly_held", `Legitimate newly held (${filterCounts.legitimate_newly_held})`],
                ["not_verified", `Not verified (${filterCounts.not_verified})`],
                ["verification_failed", `Verification failed (${filterCounts.verification_failed})`],
              ] as Array<[FilterKey, string]>
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setActiveFilter(key)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition cursor-pointer ${
                  activeFilter === key
                    ? "bg-slate-900 text-white border-slate-900"
                    : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <input
            type="search"
            aria-label="Search changed payments by ID or supplier"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter by ID or supplier..."
            className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm bg-white w-full sm:w-56"
          />
        </div>

        {/* Responsive Table */}
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-left border-collapse text-sm">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase tracking-wider text-slate-500">
              <tr>
                <th className="py-3 px-4 font-semibold">Payment</th>
                <th className="py-3 px-4 font-semibold">Supplier</th>
                <th className="py-3 px-4 font-semibold">Amount</th>
                <th className="py-3 px-4 font-semibold">Bank Verification</th>
                <th className="py-3 px-4 font-semibold">Policy A → Policy B</th>
                <th className="py-3 px-4 font-semibold">Rule Triggered</th>
                <th className="py-3 px-4 font-semibold text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {filteredPayments.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-sm text-slate-500">
                    No changed payments match the current filter.
                  </td>
                </tr>
              ) : (
                filteredPayments.map((row) => {
                  const vb = verificationBadge(row.bank_change_verification_status);
                  const isSelected = selectedCase?.payment.payment_id === row.payment_id;
                  return (
                    <tr
                      key={row.payment_id}
                      className={`hover:bg-slate-50 transition ${
                        isSelected ? "bg-indigo-50/50" : ""
                      }`}
                    >
                      <td className="py-3 px-4 font-mono text-xs font-semibold text-slate-900">
                        {row.payment_id}
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-medium text-slate-900">{row.supplier_name}</div>
                        <div className="text-xs text-slate-500">
                          {row.supplier_id} · {row.destination_country} ·{" "}
                          {row.risk_class === "scripted_high_risk"
                            ? "Scripted high-risk"
                            : row.risk_class === "unknown"
                            ? "Uploaded CSV row"
                            : "Legitimate fixture"}
                        </div>
                      </td>
                      <td className="py-3 px-4 font-mono-tabular font-semibold text-slate-900">
                        {formatUsd(row.amount_usd)}
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${vb.cls}`}
                        >
                          {vb.label}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-xs font-semibold">
                        <span
                          className={
                            row.policy_a_decision === "ALLOW"
                              ? "text-emerald-700"
                              : "text-amber-800"
                          }
                        >
                          {row.policy_a_decision}
                        </span>{" "}
                        <span className="text-slate-400">→</span>{" "}
                        <span
                          className={
                            row.policy_b_decision === "ALLOW"
                              ? "text-emerald-700"
                              : "text-amber-800"
                          }
                        >
                          {row.policy_b_decision}
                        </span>
                      </td>
                      <td className="py-3 px-4 font-mono text-xs text-slate-700">
                        {row.change_type === "held_to_allowed" ? (
                          <span className="text-emerald-700 font-sans font-medium">
                            Cleared (was {row.policy_a_rules.join(", ")})
                          </span>
                        ) : (
                          row.policy_b_rules.join(", ")
                        )}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="inline-flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => onInspectPayment(row.payment_id)}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-slate-800 hover:bg-slate-900 hover:text-white hover:border-slate-900 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
                          >
                            <FileSearch className="w-3.5 h-3.5" />
                            <span>Inspect</span>
                          </button>
                          {row.policy_b_decision === "HOLD" && !replay.is_custom_batch && (
                            <button
                              type="button"
                              disabled={escalatingPaymentId === row.payment_id}
                              onClick={(e) => {
                                e.stopPropagation();
                                onSendToWorkbench(row.payment_id);
                              }}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 disabled:opacity-60 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
                            >
                              <span>
                                {escalatingPaymentId === row.payment_id ? "..." : "Review"}
                              </span>
                              <ArrowRight className="w-3 h-3" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Turn the Result Into a Decision + Sandbox Activation */}
      <section aria-label="Policy governance decision and sandbox state" className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Record Decision Form */}
        <div className="lg:col-span-6 soft-card p-6 space-y-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <ClipboardCheck className="w-4 h-4 text-slate-700" />
                <span>Policy Decision</span>
              </div>
              <h2 className="text-lg font-bold text-slate-900 mt-0.5">
                Record Outcome for Policy B
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {labState.storage && (
                <span
                  title={labState.storage.label}
                  className={`text-[11px] font-medium px-2.5 py-0.5 rounded-full border ${
                    labState.storage.backend === "postgres"
                      ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                      : "bg-amber-50 text-amber-900 border-amber-200"
                  }`}
                >
                  {labState.storage.backend === "postgres"
                    ? "Shared Postgres"
                    : labState.storage.provider_hint === "sqlite_tmp"
                    ? "Ephemeral /tmp SQLite"
                    : "Local SQLite"}
                </span>
              )}
              <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-600">
                Simulated reviewer
              </span>
            </div>
          </div>

          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-slate-700 mb-1">
              Select disposition
            </legend>
            {(
              [
                [
                  "approve_sandbox",
                  "Approve for sandbox use",
                  "Enables activating Policy B inside this isolated sandbox session.",
                ],
                [
                  "request_revision",
                  "Request revision",
                  "Flags policy tuning needed (e.g., exempt low-value invoices or add review staff).",
                ],
                [
                  "keep_baseline",
                  "Keep the baseline",
                  "Retains Policy A only without enabling the bank-change rule.",
                ],
              ] as const
            ).map(([val, title, desc]) => (
              <label
                key={val}
                className={`flex items-start gap-3 rounded-xl border p-3 cursor-pointer transition ${
                  decisionOutcome === val
                    ? "border-slate-900 bg-slate-50"
                    : "border-slate-200 bg-white hover:bg-slate-50/70"
                }`}
              >
                <input
                  type="radio"
                  name="policy_outcome"
                  value={val}
                  checked={decisionOutcome === val}
                  onChange={() => setDecisionOutcome(val)}
                  className="mt-1"
                />
                <span className="text-xs">
                  <strong className="block text-sm text-slate-900">{title}</strong>
                  <span className="text-slate-600">{desc}</span>
                </span>
              </label>
            ))}
          </fieldset>

          <label className="block space-y-1">
            <span className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
              <UserCheck className="w-3.5 h-3.5 text-slate-500" />
              Simulated reviewer
            </span>
            <select
              value={reviewerId}
              onChange={(e) => setReviewerId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 bg-white text-sm"
            >
              {actors.map((a) => (
                <option key={a.actor_id} value={a.actor_id}>
                  {a.label}
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-1">
            <span className="text-xs font-semibold text-slate-700">
              Short rationale (required)
            </span>
            <textarea
              rows={2}
              aria-label="Policy decision rationale"
              value={rationale}
              onChange={(e) => {
                setRationale(e.target.value);
                if (formError) setFormError(null);
              }}
              placeholder="e.g., Policy B catches 18 high-risk redirects; expanding review capacity to 130 handles the 116 total holds."
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm bg-white"
            />
          </label>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <p className="text-[11px] text-slate-500 max-w-xs">
              Saving a decision records dataset &amp; policy versions but does not change the active sandbox policy until you activate it.
            </p>
            <button
              type="button"
              disabled={mutating}
              onClick={handleSaveDecision}
              className="px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
            >
              Save policy decision
            </button>
          </div>
        </div>

        {/* Active Sandbox Policy + Live Sample Tester */}
        <div className="lg:col-span-6 soft-card p-6 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Sandbox Execution State
              </div>
              <h2 className="text-lg font-bold text-slate-900 mt-0.5">
                {activeSandbox.active_policy_name}
              </h2>
            </div>
            <span
              className={`px-3 py-1 rounded-full text-xs font-bold border ${
                activeSandbox.active_policy_id === "policy_b_proposed"
                  ? "bg-indigo-600 text-white border-indigo-600"
                  : "bg-slate-100 text-slate-800 border-slate-300"
              }`}
            >
              {activeSandbox.status_label} · {activeSandbox.active_policy_version}
            </span>
          </div>

          <p className="text-xs text-slate-600 leading-relaxed">{activeSandbox.note}</p>

          <div className="flex flex-wrap items-center gap-2.5">
            {activeSandbox.active_policy_id !== "policy_b_proposed" && (
              <button
                type="button"
                disabled={mutating || !latestApprovedDecision}
                onClick={() => {
                  if (latestApprovedDecision) {
                    onActivatePolicyB(latestApprovedDecision.decision_id, reviewerId);
                  }
                }}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 disabled:opacity-45 cursor-pointer"
              >
                <ShieldCheck className="w-4 h-4" />
                <span>Activate Policy B in sandbox</span>
              </button>
            )}

            {activeSandbox.active_policy_id === "policy_b_proposed" && (
              <button
                type="button"
                disabled={mutating}
                onClick={() => onRevertPolicyA(reviewerId)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl border border-slate-300 bg-white text-slate-800 text-sm font-semibold hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
              >
                <RotateCcw className="w-4 h-4" />
                <span>Restore Policy A (Baseline)</span>
              </button>
            )}

            {!latestApprovedDecision &&
              activeSandbox.active_policy_id !== "policy_b_proposed" && (
                <span className="text-xs text-slate-500">
                  Save an “Approve for sandbox use” decision first to enable sandbox activation.
                </span>
              )}
          </div>

          {/* Live Proof That Sandbox Activation Changes Subsequent Evaluations */}
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-bold text-slate-800">
                Verify Active Sandbox Policy on a Sample Payment
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() =>
                    onEvaluateSample({
                      amount_usd: 20_000,
                      bank_change_verification_status: "not_verified",
                      supplier_name: "Harborline Logistics Ltd",
                    })
                  }
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 text-xs font-semibold hover:bg-slate-100 cursor-pointer"
                >
                  $20k Unverified
                </button>
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() => onEvaluateSample()}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 cursor-pointer"
                >
                  $42.5k Unverified
                </button>
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() =>
                    onEvaluateSample({
                      amount_usd: 20_000,
                      bank_change_verification_status: "verification_failed",
                      supplier_name: "Calder Packaging Inc",
                    })
                  }
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 text-xs font-semibold hover:bg-slate-100 cursor-pointer"
                >
                  $20k Verif. Failed
                </button>
              </div>
            </div>

            {sampleEval && (
              <div className="rounded-lg bg-white border border-slate-200 p-3 text-xs space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    {sampleEval.payment_input.supplier_name} ·{" "}
                    {formatUsd(sampleEval.payment_input.amount_usd)} (destination changed ·{" "}
                    <code>{sampleEval.payment_input.bank_change_verification_status}</code>)
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded-full font-bold border ${
                      sampleEval.evaluation.decision === "HOLD"
                        ? "bg-amber-100 text-amber-950 border-amber-300"
                        : "bg-emerald-100 text-emerald-900 border-emerald-300"
                    }`}
                  >
                    {sampleEval.evaluation.decision_label} ({sampleEval.evaluation.policy_version})
                  </span>
                </div>
                <p className="text-slate-700">{sampleEval.evaluation.reason}</p>
              </div>
            )}
          </div>

          {/* Future Capability Note — Distinct from Fixed-Batch Replay */}
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 flex items-start gap-2.5 text-xs text-slate-600">
            <Info className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
            <div>
              <strong className="text-slate-800">Future Capability — Shadow Mode:</strong>{" "}
              {labState.future_capability_note}
            </div>
          </div>
        </div>
      </section>

      {/* Persisted Saved Policy Decisions Log */}
      <section aria-label="Saved policy decisions" className="soft-card p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-slate-900">
            Saved Policy Decisions (Session History)
          </h3>
          <span className="text-xs text-slate-500">
            {decisions.length} saved {decisions.length === 1 ? "decision" : "decisions"}
          </span>
        </div>

        {decisions.length === 0 ? (
          <p className="text-sm text-slate-500">
            No policy decision recorded in this session yet. Select an outcome above and enter a short rationale to save.
          </p>
        ) : (
          <ul className="space-y-3">
            {decisions.map((d) => {
              const isActivatedByThis = activeSandbox.activated_by_decision_id === d.decision_id;
              return (
                <li
                  key={d.decision_id}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-sm space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-slate-900">{d.outcome_label}</span>
                      <span className="font-mono text-xs text-slate-500">{d.decision_id}</span>
                      {isActivatedByThis ? (
                        <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-900 border border-indigo-300">
                          Active in sandbox
                        </span>
                      ) : (
                        <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-white text-slate-600 border border-slate-200">
                          Saved decision only (not active)
                        </span>
                      )}
                    </div>
                    <span className="text-xs text-slate-500">{formatTs(d.created_at)}</span>
                  </div>
                  <p className="text-xs text-slate-800">{d.rationale}</p>
                  <div className="text-[11px] text-slate-500 flex flex-wrap gap-3">
                    <span>Reviewer: {d.reviewer_name}</span>
                    <span>Dataset: {d.dataset_version}</span>
                    <span>
                      Policies: {d.policy_a_version} vs {d.policy_b_version}
                    </span>
                    <span>
                      Capacity assumption: {d.review_capacity} ({d.comparison_counts.policy_b_capacity_status})
                    </span>
                    <span>
                      Held: A={d.comparison_counts.policy_a_held}, B={d.comparison_counts.policy_b_held}
                    </span>
                  </div>
                  {d.policy_b_is_tuned && d.policy_b_config && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-800 border border-indigo-200">
                        Bank floor:{" "}
                        {d.policy_b_config.bank_change_min_amount_usd === 0
                          ? "$0"
                          : formatUsd(d.policy_b_config.bank_change_min_amount_usd)}
                      </span>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-800 border border-indigo-200">
                        {d.policy_b_config.always_hold_failed_verification
                          ? "Verif. failed: always hold"
                          : "Verif. failed: follows floor"}
                      </span>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-800 border border-indigo-200">
                        Large cap: {formatUsd(d.policy_b_config.large_payment_threshold_usd)}
                      </span>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-800 border border-indigo-200">
                        Shell depth: {d.policy_b_config.ownership_min_intermediaries}+ hops
                      </span>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
