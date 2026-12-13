import { useState } from "react";
import { CalendarClock, Flame, ShieldCheck } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { CrisisId, CrisisReplayResponse, HerdingResponse } from "../types";

interface CashProtectionViewProps {
  herding: HerdingResponse | null;
  crisisReplay: CrisisReplayResponse | null;
  crisisId: CrisisId;
  numAgents: number;
  initialPool: number;
  vixLockThreshold: number;
  loading: boolean;
  crisisLoading: boolean;
  onChangeCrisis: (next: CrisisId) => void;
  onChangeAgents: (next: number) => void;
  onChangePool: (next: number) => void;
}

const POOL_OPTIONS = [
  { label: "$2.5M Company Cash Pool", value: 2_500_000 },
  { label: "$5.0M Company Cash Pool", value: 5_000_000 },
  { label: "$10.0M Company Cash Pool", value: 10_000_000 },
];

const CRISIS_OPTIONS: Array<{ id: CrisisId; label: string; sub: string }> = [
  { id: "svb_2023", label: "March 2023 SVB", sub: "Banking Crisis" },
  { id: "covid_2020", label: "March 2020 COVID", sub: "Global Crash" },
  { id: "carry_2024", label: "Aug 2024 Carry Unwind", sub: "Volatility Spike" },
];

export function CashProtectionView({
  herding,
  crisisReplay,
  crisisId,
  numAgents,
  initialPool,
  vixLockThreshold,
  loading,
  crisisLoading,
  onChangeCrisis,
  onChangeAgents,
  onChangePool,
}: CashProtectionViewProps) {
  const [mode, setMode] = useState<"historical" | "synthetic">("historical");

  const summary = herding?.summary;
  const series = herding?.series ?? [];
  const staticFinal = summary?.static_final_liquidity_usd ?? 0;
  const veriflowFinal = summary?.veriflow_final_liquidity_usd ?? 0;
  const savedPct = summary?.veriflow_liquidity_preserved_pct ?? 0;

  return (
    <div className="space-y-6">
      {/* Header & Mode Switcher */}
      <section className="soft-card p-6 sm:p-8 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl space-y-1">
            <h2 className="text-xl font-bold text-slate-900">
              How VeriFlow Protects Company Cash During a Market Panic
            </h2>
            <p className="text-[15px] text-slate-600">
              Test VeriFlow against real Federal Reserve historical crisis data—or stress-test 50 automated payment bots rushing for cash at once. (Active Policy VIX Lock: <span className="font-mono-tabular font-semibold text-slate-900">{vixLockThreshold}</span>)
            </p>
          </div>

          <div className="inline-flex rounded-xl bg-slate-100 p-1 border border-slate-200">
            <button
              type="button"
              onClick={() => setMode("historical")}
              className={`px-3.5 py-2 rounded-lg text-sm font-semibold flex items-center gap-2 transition cursor-pointer ${
                mode === "historical"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <CalendarClock className="w-4 h-4 text-emerald-600" />
              <span>Real Historical Crises</span>
            </button>
            <button
              type="button"
              onClick={() => setMode("synthetic")}
              className={`px-3.5 py-2 rounded-lg text-sm font-semibold flex items-center gap-2 transition cursor-pointer ${
                mode === "synthetic"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Flame className="w-4 h-4 text-amber-600" />
              <span>Synthetic 50-Bot Crash</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-2 border-t border-slate-100">
          {mode === "historical" ? (
            <div className="flex flex-wrap gap-2.5">
              {CRISIS_OPTIONS.map((opt) => {
                const active = crisisId === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => onChangeCrisis(opt.id)}
                    className={`px-4 py-2 rounded-xl border text-left transition cursor-pointer ${
                      active
                        ? "bg-slate-900 border-slate-900 text-white"
                        : "bg-slate-50 border-slate-200 text-slate-700 hover:border-slate-300"
                    }`}
                  >
                    <div className="text-sm font-semibold">{opt.label}</div>
                    <div
                      className={`text-xs ${
                        active ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {opt.sub}
                    </div>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="bg-slate-50 border border-slate-200 rounded-xl px-4 py-2.5 flex items-center gap-3">
              <span className="text-sm font-medium text-slate-700">
                Payment Bots
              </span>
              <input
                type="range"
                min={10}
                max={100}
                step={10}
                value={numAgents}
                onChange={(e) => onChangeAgents(Number(e.target.value))}
                className="accent-emerald-600 w-28 cursor-pointer"
              />
              <span className="font-mono-tabular text-sm font-bold text-slate-900 w-7 text-right">
                {numAgents}
              </span>
            </div>
          )}

          <select
            value={initialPool}
            onChange={(e) => onChangePool(Number(e.target.value))}
            className="soft-input font-medium"
          >
            {POOL_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </section>

      {mode === "historical" ? (
        <>
          {/* Historical Crisis Outcome Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <div className="soft-card p-5">
              <div className="text-sm font-medium text-slate-500">
                Without VeriFlow
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-red-600">
                ${(crisisReplay?.static_final_cash_usd ?? 0).toLocaleString("en-US")}
              </div>
              <p className="text-sm text-slate-600 mt-1">
                Unprotected daily sweeps during crisis
              </p>
            </div>

            <div className="soft-card p-5 border-emerald-200 bg-emerald-50/40">
              <div className="text-sm font-medium text-emerald-800">
                With VeriFlow Safety Lock
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-emerald-700">
                ${(crisisReplay?.veriflow_final_cash_usd ?? 0).toLocaleString("en-US")}{" "}
                <span className="text-sm font-semibold">
                  ({(crisisReplay?.veriflow_preserved_pct ?? 0).toFixed(0)}%)
                </span>
              </div>
              <p className="text-sm text-emerald-900/80 mt-1">
                Continuous taper + cooldown lock
              </p>
            </div>

            <div className="soft-card p-5">
              <div className="text-sm font-medium text-slate-500">
                Safety Lock Triggered
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-slate-900">
                {crisisReplay?.lock_trigger_date ?? "—"}
              </div>
              <p className="text-sm text-slate-600 mt-1">
                Locked for {crisisReplay?.days_locked ?? 0} business days
              </p>
            </div>

            <div className="soft-card p-5">
              <div className="text-sm font-medium text-slate-500">
                Peak Market Stress (VIX)
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-amber-700">
                {(crisisReplay?.peak_vix ?? 0).toFixed(2)}
              </div>
              <p className="text-sm text-slate-600 mt-1">
                Min 10Y-2Y spread: {(crisisReplay?.min_spread_10y2y ?? 0).toFixed(2)}%
              </p>
            </div>
          </div>

          {/* Historical Crisis Chart */}
          <section className="soft-card p-6 sm:p-8 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
                  <ShieldCheck className="w-5 h-5 text-emerald-600" />
                  <span>{crisisReplay?.crisis_name ?? "Historical Crisis Replay"}</span>
                </h3>
                <p className="text-sm text-slate-600">
                  Real Federal Reserve daily VIX &amp; Treasury curve data ({crisisReplay?.start_date} to {crisisReplay?.end_date})
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-5 text-sm font-medium">
                <span className="flex items-center gap-2 text-emerald-700">
                  <span className="w-3.5 h-1 rounded bg-emerald-600 inline-block" />
                  With VeriFlow (Cash Saved)
                </span>
                <span className="flex items-center gap-2 text-red-600">
                  <span className="w-3.5 h-1 rounded bg-red-500 inline-block" />
                  Without VeriFlow (Drained)
                </span>
              </div>
            </div>

            <div className="h-[380px] w-full">
              {crisisLoading && !crisisReplay ? (
                <div className="h-full flex items-center justify-center text-slate-500">
                  Loading historical crisis replay...
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart
                    data={crisisReplay?.series ?? []}
                    margin={{ top: 24, right: 24, left: 16, bottom: 12 }}
                  >
                    <defs>
                      <linearGradient id="histVeriflowGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#10B981" stopOpacity={0.25} />
                        <stop offset="95%" stopColor="#10B981" stopOpacity={0.02} />
                      </linearGradient>
                      <linearGradient id="histStaticGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#EF4444" stopOpacity={0.22} />
                        <stop offset="95%" stopColor="#EF4444" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="date"
                      stroke="#64748B"
                      minTickGap={32}
                      tick={{ fontSize: 12, fill: "#475569" }}
                    />
                    <YAxis
                      stroke="#64748B"
                      domain={[0, initialPool]}
                      tick={{ fontSize: 13, fill: "#475569" }}
                      tickFormatter={(v: number) => `$${(v / 1_000_000).toFixed(1)}M`}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        border: "1px solid #E2E8F0",
                        borderRadius: "12px",
                        boxShadow: "0 8px 24px rgba(15, 23, 42, 0.12)",
                        fontSize: "14px",
                        color: "#0F172A",
                      }}
                      formatter={(value: number, name: string) => [
                        `$${Number(value).toLocaleString("en-US")}`,
                        name === "veriflow_cash_usd"
                          ? "With VeriFlow"
                          : "Without VeriFlow",
                      ]}
                      labelFormatter={(date) => `Date: ${date}`}
                    />
                    {crisisReplay?.lock_trigger_date && (
                      <ReferenceLine
                        x={crisisReplay.lock_trigger_date}
                        stroke="#D97706"
                        strokeWidth={2}
                        strokeDasharray="4 4"
                        label={{
                          value: `Lock Activated (${crisisReplay.lock_trigger_date})`,
                          position: "insideTopLeft",
                          dx: 10,
                          dy: 10,
                          fill: "#B45309",
                          fontSize: 12,
                          fontWeight: 600,
                        }}
                      />
                    )}
                    <Area
                      type="monotone"
                      dataKey="veriflow_cash_usd"
                      stroke="#059669"
                      strokeWidth={3}
                      fill="url(#histVeriflowGrad)"
                    />
                    <Area
                      type="monotone"
                      dataKey="static_cash_usd"
                      stroke="#DC2626"
                      strokeWidth={2.5}
                      strokeDasharray="6 4"
                      fill="url(#histStaticGrad)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </section>
        </>
      ) : (
        <>
          {/* Synthetic 50-Bot Crash Outcome Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="soft-card p-6">
              <div className="text-sm font-medium text-slate-500">
                Without VeriFlow
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-red-600">
                ${staticFinal.toLocaleString("en-US")}{" "}
                <span className="text-base font-semibold">
                  {staticFinal === 0 ? "(Cash runs out to $0)" : "remaining"}
                </span>
              </div>
              <p className="text-sm text-slate-600 mt-1">
                Fixed limits let bots drain the account during panic.
              </p>
            </div>

            <div className="soft-card p-6 border-emerald-200 bg-emerald-50/40">
              <div className="text-sm font-medium text-emerald-800">
                With VeriFlow Safety Lock
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-emerald-700">
                ${veriflowFinal.toLocaleString("en-US")}{" "}
                <span className="text-base font-semibold">
                  ({savedPct.toFixed(0)}% Cash Saved)
                </span>
              </div>
              <p className="text-sm text-emerald-900/80 mt-1">
                Automatically freezes non-essential sweeps on market shock.
              </p>
            </div>

            <div className="soft-card p-6">
              <div className="text-sm font-medium text-slate-500">
                Panic Transfers Stopped
              </div>
              <div className="mt-2 text-2xl font-bold font-mono-tabular text-slate-900">
                {(summary?.total_herding_intents_blocked ?? 0).toLocaleString("en-US")}
              </div>
              <p className="text-sm text-slate-600 mt-1">
                Blocked instantly after market panic begins at Step 5.
              </p>
            </div>
          </div>

          {/* Synthetic 50-Bot Chart */}
          <section className="soft-card p-6 sm:p-8 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold text-slate-900">
                  Company Cash Balance Over Time
                </h3>
                <p className="text-sm text-slate-600">
                  Normal operations (Steps 0–4) followed by a sudden market crash (Steps 5–19)
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-5 text-sm font-medium">
                <span className="flex items-center gap-2 text-emerald-700">
                  <span className="w-3.5 h-1 rounded bg-emerald-600 inline-block" />
                  With VeriFlow (Cash Saved)
                </span>
                <span className="flex items-center gap-2 text-red-600">
                  <span className="w-3.5 h-1 rounded bg-red-500 inline-block" />
                  Without VeriFlow (Cash runs out to $0)
                </span>
              </div>
            </div>

            <div className="h-[380px] w-full">
              {loading && series.length === 0 ? (
                <div className="h-full flex items-center justify-center text-slate-500">
                  Running market crash simulation...
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={series} margin={{ top: 24, right: 24, left: 16, bottom: 12 }}>
                    <defs>
                      <linearGradient id="lightVeriflowGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#10B981" stopOpacity={0.25} />
                        <stop offset="95%" stopColor="#10B981" stopOpacity={0.02} />
                      </linearGradient>
                      <linearGradient id="lightStaticGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#EF4444" stopOpacity={0.22} />
                        <stop offset="95%" stopColor="#EF4444" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="step"
                      stroke="#64748B"
                      tick={{ fontSize: 13, fill: "#475569" }}
                      tickFormatter={(s) => `Step ${s}`}
                    />
                    <YAxis
                      stroke="#64748B"
                      domain={[0, initialPool]}
                      tick={{ fontSize: 13, fill: "#475569" }}
                      tickFormatter={(v: number) => `$${(v / 1_000_000).toFixed(1)}M`}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        border: "1px solid #E2E8F0",
                        borderRadius: "12px",
                        boxShadow: "0 8px 24px rgba(15, 23, 42, 0.12)",
                        fontSize: "14px",
                        color: "#0F172A",
                      }}
                      formatter={(value: number, name: string) => [
                        `$${Number(value).toLocaleString("en-US")}`,
                        name === "veriflow_liquidity_usd"
                          ? "With VeriFlow"
                          : "Without VeriFlow",
                      ]}
                      labelFormatter={(step) =>
                        Number(step) >= 5
                          ? `Step ${step} — Market Panic Active`
                          : `Step ${step} — Normal Business Day`
                      }
                    />
                    <ReferenceLine
                      x={5}
                      stroke="#D97706"
                      strokeWidth={2}
                      strokeDasharray="4 4"
                      label={{
                        value: "Market Panic Begins",
                        position: "insideTopLeft",
                        dx: 10,
                        dy: 10,
                        fill: "#B45309",
                        fontSize: 13,
                        fontWeight: 600,
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="veriflow_liquidity_usd"
                      stroke="#059669"
                      strokeWidth={3}
                      fill="url(#lightVeriflowGrad)"
                    />
                    <Area
                      type="monotone"
                      dataKey="static_liquidity_usd"
                      stroke="#DC2626"
                      strokeWidth={2.5}
                      strokeDasharray="6 4"
                      fill="url(#lightStaticGrad)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
