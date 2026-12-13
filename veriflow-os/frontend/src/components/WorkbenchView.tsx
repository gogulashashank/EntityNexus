import { useCallback, useEffect, useState } from "react";
import {
  Briefcase,
  CheckCircle2,
  Download,
  FileWarning,
  Play,
  SlidersHorizontal,
  Upload,
  XCircle,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  PolicyOverrides,
  SarDossierResponse,
  ShadowReplayResponse,
  WorkbenchCase,
} from "../types";

interface WorkbenchViewProps {
  apiBase: string;
  policyOverrides: PolicyOverrides;
}

function parseSafeNumber(raw: string | undefined, fallback: number, isPercent = false): number {
  if (!raw) return fallback;
  const hasPct = raw.includes("%");
  const cleaned = raw.replace(/[$,%\s]/g, "");
  if (!cleaned) return fallback;
  const parsed = Number(cleaned);
  if (!Number.isFinite(parsed)) return fallback;
  if (isPercent && (hasPct || parsed > 1)) return parsed / 100;
  return parsed;
}

function parseCsvRows(csvText: string): Array<Record<string, unknown>> {
  const lines = csvText
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length < 2) return [];
  const headers = lines[0].split(",").map((h) => h.trim().toLowerCase());
  return lines.slice(1, 1001).map((line, idx) => {
    const cols = line.split(",").map((c) => c.trim());
    const obj: Record<string, string> = {};
    headers.forEach((h, i) => {
      obj[h] = cols[i] ?? "";
    });
    return {
      tx_id: obj.tx_id || `CSV-${idx + 1}`,
      sender: obj.sender || "Uploaded Debtor",
      receiver: obj.receiver || "Uploaded Beneficiary",
      country: obj.country || "US",
      amount_usd: parseSafeNumber(obj.amount_usd, 25_000),
      channel: obj.channel || "SWIFT",
      reason: obj.reason || "Uploaded corporate payment",
      hidden_ubo_pct: parseSafeNumber(obj.hidden_ubo_pct, 0, true),
      sanctioned_hop: obj.sanctioned_hop?.toLowerCase() === "true" || obj.sanctioned_hop === "1",
      structuring_burst: obj.structuring_burst?.toLowerCase() === "true" || obj.structuring_burst === "1",
    };
  });
}

export function WorkbenchView({ apiBase, policyOverrides }: WorkbenchViewProps) {
  const [batchSize, setBatchSize] = useState(500);
  const [replay, setReplay] = useState<ShadowReplayResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [csvNotice, setCsvNotice] = useState<string | null>(null);

  const [selectedCaseId, setSelectedCaseId] = useState<string>("CASE-901");
  const [caseStatusMap, setCaseStatusMap] = useState<Record<string, string>>({});
  const [analystNote, setAnalystNote] = useState(
    "Verified beneficial ownership lineage & pre-settlement risk telemetry."
  );
  const [sarResult, setSarResult] = useState<SarDossierResponse | null>(null);
  const [sarLoading, setSarLoading] = useState(false);

  const runReplay = useCallback(
    async (size: number, customRows?: Array<Record<string, unknown>>) => {
      setLoading(true);
      try {
        const res = await fetch(`${apiBase}/api/shadow-replay`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            batch_size: size,
            policy_overrides: policyOverrides,
            custom_rows: customRows ?? null,
          }),
        });
        if (!res.ok) throw new Error("Shadow replay failed");
        const body: ShadowReplayResponse = await res.json();
        setReplay(body);
        if (body.case_queue.length > 0 && !selectedCaseId) {
          setSelectedCaseId(body.case_queue[0].case_id);
        }
      } finally {
        setLoading(false);
      }
    },
    [apiBase, policyOverrides, selectedCaseId]
  );

  useEffect(() => {
    runReplay(batchSize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [policyOverrides]);

  const handleCsvUpload = async (file: File) => {
    const text = await file.text();
    const parsed = parseCsvRows(text);
    if (parsed.length === 0) {
      setCsvNotice("Could not parse CSV rows (needs header + at least 1 row).");
      return;
    }
    setCsvNotice(`Loaded ${parsed.length} rows from ${file.name}`);
    await runReplay(parsed.length, parsed);
  };

  const activeCase: WorkbenchCase | undefined =
    replay?.case_queue.find((c) => c.case_id === selectedCaseId) ??
    replay?.case_queue[0];

  const handleAnalystAction = async (action: "APPROVE" | "BLOCK" | "FILE_SAR") => {
    if (!activeCase) return;
    setSarLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/workbench/sar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          case_payload: activeCase,
          analyst_action: action,
          analyst_note: analystNote,
          analyst_id: "MLRO-LDN-01",
          policy_overrides: policyOverrides,
        }),
      });
      if (!res.ok) throw new Error("Failed to generate dossier");
      const dossier: SarDossierResponse = await res.json();
      setSarResult(dossier);
      setCaseStatusMap((prev) => ({ ...prev, [activeCase.case_id]: action }));

      if (action === "FILE_SAR") {
        const blob = new Blob([JSON.stringify(dossier, null, 2)], {
          type: "application/json",
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `veriflow_sar_dossier_${activeCase.case_id}.json`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      }
    } finally {
      setSarLoading(false);
    }
  };

  const comp = replay?.comparison;

  return (
    <div className="space-y-8">
      {/* Shadow-Mode Batch ROI Simulator */}
      <section className="soft-card p-6 sm:p-8 space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-700">
              <SlidersHorizontal className="w-4 h-4" />
              <span>Shadow-Mode Parallel Evaluation</span>
              <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono-tabular normal-case">
                Active Cap: ${policyOverrides.base_transfer_limit_usd.toLocaleString("en-US")}
              </span>
            </div>
            <h2 className="text-xl font-bold text-slate-900">
              Legacy Static AML Rules vs. VeriFlow — Live Batch ROI
            </h2>
            <p className="text-[15px] text-slate-600">
              Simulate 30 days of shadow-mode execution alongside legacy threshold rules. VeriFlow eliminates false-positive noise on legitimate cross-border suppliers while catching hidden shells and prompt hacks.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={batchSize}
              onChange={(e) => {
                const sz = Number(e.target.value);
                setBatchSize(sz);
                setCsvNotice(null);
                runReplay(sz);
              }}
              className="soft-input font-medium text-sm"
            >
              <option value={250}>250 Wire Batch</option>
              <option value={500}>500 Wire Batch</option>
              <option value={1000}>1,000 Wire Batch</option>
            </select>

            <button
              type="button"
              disabled={loading}
              onClick={() => {
                setCsvNotice(null);
                runReplay(batchSize);
              }}
              className="px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold flex items-center gap-2 cursor-pointer"
            >
              <Play className="w-4 h-4" />
              <span>{loading ? "Replaying..." : "Run Shadow Replay"}</span>
            </button>

            <label className="px-4 py-2.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-sm font-semibold flex items-center gap-2 cursor-pointer">
              <Upload className="w-4 h-4" />
              <span>Upload CSV</span>
              <input
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleCsvUpload(f);
                }}
              />
            </label>
          </div>
        </div>

        {csvNotice && (
          <div className="text-xs font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
            {csvNotice}
          </div>
        )}

        {comp && (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {(() => {
                const isReduction = comp.false_positive_reduction_pct >= 0;
                return (
                  <div
                    className={`rounded-xl border p-5 ${
                      isReduction
                        ? "bg-emerald-50/70 border-emerald-200"
                        : "bg-amber-50/70 border-amber-200"
                    }`}
                  >
                    <div
                      className={`text-xs font-semibold uppercase ${
                        isReduction ? "text-emerald-800" : "text-amber-800"
                      }`}
                    >
                      {isReduction ? "False Positives Eliminated" : "Extra Escalations (Tight Cap)"}
                    </div>
                    <div
                      className={`mt-1.5 text-2xl font-bold font-mono-tabular ${
                        isReduction ? "text-emerald-700" : "text-amber-800"
                      }`}
                    >
                      {isReduction
                        ? `-${comp.false_positive_reduction_pct}%`
                        : `+${Math.abs(comp.false_positive_reduction_pct)}%`}
                    </div>
                    <div
                      className={`text-xs mt-1 ${
                        isReduction ? "text-emerald-900/80" : "text-amber-900/80"
                      }`}
                    >
                      {comp.legacy_false_positives} legacy FPs → {comp.veriflow_false_positives} VeriFlow
                    </div>
                  </div>
                );
              })()}

              <div className="rounded-xl bg-slate-50 border border-slate-200 p-5">
                <div className="text-xs font-semibold uppercase text-slate-500">
                  Illicit Rings Caught
                </div>
                <div className="mt-1.5 text-2xl font-bold font-mono-tabular text-slate-900">
                  {comp.veriflow_illicit_caught} / {comp.illicit_wires}
                </div>
                <div className="text-xs text-slate-600 mt-1">
                  Legacy static rules caught only {comp.legacy_illicit_caught}
                </div>
              </div>

              <div className="rounded-xl bg-slate-50 border border-slate-200 p-5">
                <div className="text-xs font-semibold uppercase text-slate-500">
                  Analyst Hours Saved
                </div>
                <div className="mt-1.5 text-2xl font-bold font-mono-tabular text-slate-900">
                  {comp.analyst_hours_saved} hrs
                </div>
                <div className="text-xs text-slate-600 mt-1">
                  Per {comp.total_wires}-wire batch ({comp.legacy_analyst_hours}h →{" "}
                  {comp.veriflow_analyst_hours}h)
                </div>
              </div>

              <div className="rounded-xl bg-slate-50 border border-slate-200 p-5">
                <div className="text-xs font-semibold uppercase text-slate-500">
                  Illicit Volume Blocked
                </div>
                <div className="mt-1.5 text-2xl font-bold font-mono-tabular text-slate-900">
                  ${comp.illicit_volume_blocked_usd.toLocaleString("en-US")}
                </div>
                <div className="text-xs text-slate-600 mt-1">
                  Prevented pre-settlement across {comp.total_wires} wires
                </div>
              </div>
            </div>

            <div className="h-[260px] w-full pt-2">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={replay.chart_series} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
                  <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" />
                  <XAxis dataKey="metric" tick={{ fontSize: 12, fill: "#475569" }} />
                  <YAxis tick={{ fontSize: 12, fill: "#475569" }} />
                  <Tooltip />
                  <Bar dataKey="legacy" name="Legacy Static Rules" fill="#DC2626" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="veriflow" name="VeriFlow Firewall" fill="#059669" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        )}
      </section>

      {/* Investigator Workbench + 1-Click Auto-SAR */}
      {replay && activeCase && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          <div className="lg:col-span-5 soft-card p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <Briefcase className="w-5 h-5 text-slate-700" />
                FinCrime Review Queue ({replay.case_queue.length})
              </h3>
              <span className="text-xs font-medium text-slate-500">MLRO Escalations</span>
            </div>

            <div className="space-y-2.5 max-h-[460px] overflow-y-auto pr-1">
              {replay.case_queue.map((item) => {
                const selected = item.case_id === activeCase.case_id;
                const resolvedStatus = caseStatusMap[item.case_id] ?? item.status;
                return (
                  <button
                    key={item.case_id}
                    type="button"
                    onClick={() => {
                      setSelectedCaseId(item.case_id);
                      setSarResult(null);
                    }}
                    className={`w-full rounded-xl border p-3.5 text-left transition cursor-pointer ${
                      selected
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white border-slate-200 hover:border-slate-300 text-slate-900"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono-tabular text-xs font-semibold">
                        {item.case_id} · ${item.amount_usd.toLocaleString("en-US")}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                          resolvedStatus === "APPROVE"
                            ? "bg-emerald-100 text-emerald-800"
                            : resolvedStatus === "FILE_SAR" || resolvedStatus === "BLOCK"
                              ? "bg-red-100 text-red-800"
                              : selected
                                ? "bg-amber-400 text-slate-950"
                                : "bg-amber-100 text-amber-900"
                        }`}
                      >
                        {resolvedStatus}
                      </span>
                    </div>
                    <div className="text-sm font-semibold mt-1 truncate">
                      {item.receiver_name} ({item.jurisdiction})
                    </div>
                    <div className={`text-xs mt-0.5 ${selected ? "text-slate-300" : "text-slate-500"}`}>
                      {item.triggered_rule} · SLA {item.sla_minutes_remaining}m
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-7 soft-card p-6 sm:p-8 space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-slate-200">
              <div>
                <span className="text-xs font-mono-tabular font-semibold uppercase text-amber-700">
                  {activeCase.case_id} · SLA {activeCase.sla_minutes_remaining} min remaining
                </span>
                <h3 className="text-xl font-bold text-slate-900 mt-0.5">
                  {activeCase.receiver_name} ({activeCase.jurisdiction})
                </h3>
                <p className="text-sm text-slate-600 mt-0.5">
                  Triggered Rule: <code className="font-mono-tabular">{activeCase.triggered_rule}</code> · Reason:{" "}
                  {activeCase.stated_reason}
                </p>
              </div>
              <div className="text-right">
                <div className="text-xs text-slate-500">Wire Amount</div>
                <div className="text-xl font-bold font-mono-tabular text-slate-900">
                  ${activeCase.amount_usd.toLocaleString("en-US")}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs font-mono-tabular">
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                <span className="text-slate-500 block">Effective UBO</span>
                <span className="font-semibold text-slate-900">
                  {(activeCase.effective_ubo_pct * 100).toFixed(1)}%
                </span>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                <span className="text-slate-500 block">Sanctions Match</span>
                <span className="font-semibold text-slate-900">
                  {activeCase.sanctions_hit ? "POSITIVE HIT" : "Clear"}
                </span>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                <span className="text-slate-500 block">WL Topology Hash</span>
                <span className="font-semibold text-slate-900 truncate block">
                  {activeCase.topology_hash}
                </span>
              </div>
            </div>

            <label className="block">
              <span className="text-sm font-medium text-slate-700 block mb-1.5">
                MLRO / Investigator Audit Note (Appended to SHA-256 Chain)
              </span>
              <textarea
                rows={2}
                value={analystNote}
                onChange={(e) => setAnalystNote(e.target.value)}
                className="soft-input w-full text-sm"
              />
            </label>

            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                disabled={sarLoading}
                onClick={() => handleAnalystAction("APPROVE")}
                className="px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold flex items-center gap-2 cursor-pointer"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>Sign &amp; Approve Release</span>
              </button>
              <button
                type="button"
                disabled={sarLoading}
                onClick={() => handleAnalystAction("BLOCK")}
                className="px-4 py-2.5 rounded-xl border border-red-300 bg-red-50 hover:bg-red-100 text-red-800 text-sm font-semibold flex items-center gap-2 cursor-pointer"
              >
                <XCircle className="w-4 h-4" />
                <span>Confirm Permanent Block</span>
              </button>
              <button
                type="button"
                disabled={sarLoading}
                onClick={() => handleAnalystAction("FILE_SAR")}
                className="px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold flex items-center gap-2 cursor-pointer"
              >
                <Download className="w-4 h-4" />
                <span>File &amp; Download SAR / STR Dossier</span>
              </button>
            </div>

            {sarResult && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 p-4 space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-emerald-900">
                  <span className="flex items-center gap-1.5">
                    <FileWarning className="w-4 h-4 text-emerald-700" />
                    {sarResult.sar_reference_id} ({sarResult.operator_decision})
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono-tabular text-[11px] px-2 py-0.5 rounded bg-white border border-emerald-200 text-emerald-800">
                      {sarResult.schema}
                    </span>
                    <span>{sarResult.filing_jurisdiction}</span>
                  </div>
                </div>
                <p className="text-emerald-950">{sarResult.suspicious_activity_summary}</p>
                <div className="font-mono-tabular bg-white border border-emerald-200 rounded-lg p-2 break-all text-slate-800">
                  Chained Operator Receipt: {sarResult.chained_operator_receipt_hash}
                </div>
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
