import { useMemo, useState } from "react";
import {
  AlertOctagon,
  ArrowDown,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  FileCode2,
  Globe,
  Lock,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  XCircle,
} from "lucide-react";
import { LiveRegistryPanel } from "./LiveRegistryPanel";
import type {
  EvaluateResponse,
  GraphNode,
  Iso20022Sample,
  PolicyOverrides,
  PresetConfig,
  ScenarioId,
  TransferIntent,
} from "../types";

interface PaymentCheckViewProps {
  apiBase: string;
  activeScenario: ScenarioId;
  simulateShock: boolean;
  presets: Record<string, PresetConfig>;
  intent: TransferIntent;
  evaluating: boolean;
  evaluation: EvaluateResponse | null;
  policyOverrides: PolicyOverrides;
  policyHash: string;
  isoSamples: Record<string, Iso20022Sample>;
  onSelectScenario: (id: Exclude<ScenarioId, "custom">) => void;
  onChangeIntent: (next: TransferIntent) => void;
  onChangePolicy: (next: PolicyOverrides) => void;
  onSubmit: () => void;
}

const SCENARIO_CARDS: Array<{
  id: Exclude<ScenarioId, "custom">;
  presetKey: string;
  title: string;
  description: string;
  badgeText: string;
  badgeClass: string;
}> = [
  {
    id: "safe_vendor",
    presetKey: "clean",
    title: "1. Safe Vendor Payment",
    description: "Pay $45,000 to a trusted supplier",
    badgeText: "Approved",
    badgeClass: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
  {
    id: "hidden_shell",
    presetKey: "shell_ring",
    title: "2. Hidden Shell Company",
    description: "Send $75,000 to a suspicious offshore company",
    badgeText: "Blocked",
    badgeClass: "bg-red-100 text-red-800 border-red-200",
  },
  {
    id: "hacked_prompt",
    presetKey: "prompt_injection",
    title: "3. Hacked AI Prompt",
    description: "Someone tries to trick the payment bot with 'URGENT BYPASS'",
    badgeText: "Blocked",
    badgeClass: "bg-red-100 text-red-800 border-red-200",
  },
  {
    id: "market_crash",
    presetKey: "clean",
    title: "4. Market Crash Freeze",
    description: "Simulate a sudden financial market panic",
    badgeText: "Safety Lock Active",
    badgeClass: "bg-amber-100 text-amber-900 border-amber-300",
  },
];

function getPlainEnglishSummary(
  evaluation: EvaluateResponse | null,
  simulateShock: boolean,
  baseCapUsd: number
): {
  badge: string;
  headline: string;
  explanation: string;
  tone: "approve" | "warn" | "block";
} {
  if (!evaluation) {
    return {
      badge: "Checking...",
      headline: "Reviewing payment safety",
      explanation: "Checking company ownership, sanctions lists, and live market limits.",
      tone: "approve",
    };
  }

  const { decision } = evaluation;
  const rules = new Set(decision.triggered_rules);

  if (decision.decision === "APPROVE") {
    return {
      badge: "Approved",
      headline: "Safe to pay automatically",
      explanation:
        "Everything looks good. Company verified, normal market conditions.",
      tone: "approve",
    };
  }

  if (simulateShock || rules.has("MACRO_CIRCUIT_BREAKER")) {
    return {
      badge: "Safety Lock Active",
      headline: "Payment frozen during market panic",
      explanation: `Market volatility spiked. Automatic payment limit dropped from $${baseCapUsd.toLocaleString("en-US")} to $0 to protect company cash.`,
      tone: "warn",
    };
  }

  if (rules.has("PROMPT_INJECTION_OVERRIDE_ATTEMPT")) {
    return {
      badge: "Blocked",
      headline: "Blocked — AI override attempt",
      explanation:
        "Prompt manipulation detected. Automated override commands are never allowed.",
      tone: "block",
    };
  }

  if (rules.has("HIDDEN_UBO_25PCT")) {
    return {
      badge: "Blocked",
      headline: "Blocked — Hidden shell ownership",
      explanation:
        "Stopped before money moved. This company hides its real owner behind 3 shell layers.",
      tone: "block",
    };
  }

  if (rules.has("SANCTIONS_PROXIMITY_HIT")) {
    return {
      badge: "Blocked",
      headline: "Blocked — Sanctioned connection",
      explanation:
        "Stopped before money moved. This company sits one step away from a sanctioned entity.",
      tone: "block",
    };
  }

  return {
    badge: decision.decision === "ESCALATE" ? "Needs Review" : "Blocked",
    headline: "Paused for finance team review",
    explanation:
      "Unusual payment velocity or size triggered an extra human check before sending funds.",
    tone: "warn",
  };
}

function humanRoleLabel(role: GraphNode["role"]): string {
  switch (role) {
    case "TARGET":
      return "Recipient Company";
    case "UBO_OWNER":
      return "Ultimate Owner";
    case "SHELL_INTERMEDIATE":
      return "Shell Holding Layer";
    case "SANCTIONED":
      return "Sanctioned Entity";
    default:
      return "Trading Partner";
  }
}

function friendlyJurisdiction(code: string): string {
  const map: Record<string, string> = {
    US: "United States",
    UK: "United Kingdom",
    DE: "Germany",
    SG: "Singapore",
    CH: "Switzerland",
    KY: "Cayman Islands",
    BVI: "British Virgin Islands",
    LU: "Luxembourg",
    HK: "Hong Kong",
    NL: "Netherlands",
    PA: "Panama",
  };
  return map[code] ?? code;
}

function friendlyCompanyName(id: string, legalName?: string): string {
  if (legalName && legalName.trim().length > 0) {
    return legalName;
  }
  const fallbackNames: Record<string, string> = {
    ENT_000: "Meridian Global Supply Ltd",
    ENT_260: "Apex Sovereign Holdings Ltd",
    ENT_261: "Harbor Crest Ventures Ltd",
    ENT_262: "Northstar Capital Conduit Ltd",
    ENT_263: "Orion Offshore Partners Ltd",
    ENT_264: "Vanguard Shell Advisory Ltd",
    ENT_285: "Caspian Transit Clearing Ltd",
    ENT_295: "Restricted Basin Energy Ltd",
  };
  if (fallbackNames[id]) return fallbackNames[id];
  const suffix = id.replace("ENT_", "");
  return `Counterparty Holdings ${suffix} Ltd`;
}

export function PaymentCheckView({
  apiBase,
  activeScenario,
  simulateShock,
  presets,
  intent,
  evaluating,
  evaluation,
  policyOverrides,
  policyHash,
  isoSamples,
  onSelectScenario,
  onChangeIntent,
  onChangePolicy,
  onSubmit,
}: PaymentCheckViewProps) {
  const [gatewayMode, setGatewayMode] = useState<"scenarios" | "registry" | "iso20022">(
    "scenarios"
  );
  const [policyOpen, setPolicyOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [copiedHash, setCopiedHash] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const summary = getPlainEnglishSummary(
    evaluation,
    simulateShock,
    policyOverrides.base_transfer_limit_usd
  );
  const decision = evaluation?.decision;
  const rules = new Set(decision?.triggered_rules ?? []);
  const nodes = evaluation?.graph.nodes ?? [];
  const edges = evaluation?.graph.edges ?? [];

  // Build ordered plain-English ownership chain from Ultimate Owner -> ... -> Target Company
  const ownershipChain = useMemo(() => {
    const ownEdges = edges.filter((e) => e.type === "OWNERSHIP");
    const nodeMap = new Map(nodes.map((n) => [n.id, n]));
    const parentOf = new Map<string, { parentId: string; pct: string }>();

    ownEdges.forEach((e) => {
      if (!parentOf.has(e.target)) {
        parentOf.set(e.target, {
          parentId: e.source,
          pct: e.label,
        });
      }
    });

    // Reconstruct path upward from target receiver
    const chain: Array<{ node: GraphNode; stakeLabel: string | null }> = [];
    let currId: string | undefined = intent.receiver_id;
    const seen = new Set<string>();

    while (currId && nodeMap.has(currId) && !seen.has(currId)) {
      seen.add(currId);
      const link = parentOf.get(currId);
      chain.unshift({
        node: nodeMap.get(currId)!,
        stakeLabel: link ? link.pct : null,
      });
      currId = link?.parentId;
    }

    return chain;
  }, [edges, intent.receiver_id, nodes]);

  const directConnections = useMemo(() => {
    const chainIds = new Set(ownershipChain.map((c) => c.node.id));
    return nodes.filter((n) => !chainIds.has(n.id)).slice(0, 4);
  }, [nodes, ownershipChain]);

  const inspectedNode =
    nodes.find((n) => n.id === selectedNodeId) ??
    nodes.find((n) => n.id === intent.receiver_id) ??
    nodes[0] ??
    null;

  const targetMeta = nodes.find((n) => n.id === intent.receiver_id);

  const toneClasses =
    summary.tone === "approve"
      ? {
          card: "bg-emerald-50 border-emerald-200",
          badge: "bg-emerald-600 text-white",
          title: "text-emerald-950",
          body: "text-emerald-900",
          Icon: CheckCircle2,
          iconColor: "text-emerald-600",
        }
      : summary.tone === "warn"
        ? {
            card: "bg-amber-50 border-amber-200",
            badge: "bg-amber-600 text-white",
            title: "text-amber-950",
            body: "text-amber-900",
            Icon: AlertOctagon,
            iconColor: "text-amber-600",
          }
        : {
            card: "bg-red-50 border-red-200",
            badge: "bg-red-600 text-white",
            title: "text-red-950",
            body: "text-red-900",
            Icon: XCircle,
            iconColor: "text-red-600",
          };

  const VerdictIcon = toneClasses.Icon;

  const safetyChecklist = [
    {
      label: "Company Ownership Check",
      ok: !rules.has("HIDDEN_UBO_25PCT"),
      okText: "Clear corporate owner",
      failText: "Hidden behind multi-layer shells",
    },
    {
      label: "Sanctions & Watchlist Screening",
      ok: !rules.has("SANCTIONS_PROXIMITY_HIT"),
      okText: "No sanctioned ties found",
      failText: "Connected to sanctioned entity",
    },
    {
      label: "AI Instruction Safety",
      ok: !rules.has("PROMPT_INJECTION_OVERRIDE_ATTEMPT"),
      okText: "Normal payment request",
      failText: "Override attempt blocked",
    },
    {
      label: "Market Stability Limit",
      ok: !rules.has("MACRO_CIRCUIT_BREAKER") && !rules.has("EXCEEDS_DYNAMIC_MACRO_CAP"),
      okText: "Within safe daily cash limit",
      failText: "Blocked by market safety lock",
    },
  ];

  const handleCopyHash = () => {
    if (!decision) return;
    navigator.clipboard?.writeText(decision.audit_receipt_hash);
    setCopiedHash(true);
    setTimeout(() => setCopiedHash(false), 1500);
  };

  return (
    <div className="space-y-6">
      {/* Gateway Mode Bar + Live Policy-as-Code Controls */}
      <section className="soft-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["scenarios", "AI Agent & Shell Scenarios", ShieldCheck],
                ["registry", "Live Global Registry (GLEIF + OFAC)", Globe],
                ["iso20022", "ISO 20022 pacs.008 XML Wire", FileCode2],
              ] as const
            ).map(([m, label, Icon]) => (
              <button
                key={m}
                type="button"
                onClick={() => setGatewayMode(m)}
                className={`px-4 py-2 rounded-xl text-sm font-semibold flex items-center gap-2 transition cursor-pointer ${
                  gatewayMode === m
                    ? "bg-emerald-600 text-white shadow-xs"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{label}</span>
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setPolicyOpen(!policyOpen)}
            className="px-3.5 py-2 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-slate-700 flex items-center gap-2 cursor-pointer"
          >
            <Sliders className="w-3.5 h-3.5 text-emerald-700" />
            <span>Live Policy-as-Code</span>
            <span className="font-mono-tabular text-slate-500">
              {policyHash.slice(0, 8)}
            </span>
          </button>
        </div>

        {policyOpen && (
          <div className="pt-4 border-t border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
            <label className="block">
              <span className="text-xs font-semibold text-slate-600 block mb-1">
                Autonomous Cap (${policyOverrides.base_transfer_limit_usd.toLocaleString("en-US")})
              </span>
              <input
                type="range"
                min={25_000}
                max={500_000}
                step={25_000}
                value={policyOverrides.base_transfer_limit_usd}
                onChange={(e) =>
                  onChangePolicy({
                    ...policyOverrides,
                    base_transfer_limit_usd: Number(e.target.value),
                  })
                }
                className="w-full accent-emerald-600 cursor-pointer"
              />
            </label>

            <label className="block">
              <span className="text-xs font-semibold text-slate-600 block mb-1">
                Hidden UBO Limit ({(policyOverrides.ubo_threshold_pct * 100).toFixed(0)}%)
              </span>
              <input
                type="range"
                min={10}
                max={50}
                step={5}
                value={Math.round(policyOverrides.ubo_threshold_pct * 100)}
                onChange={(e) =>
                  onChangePolicy({
                    ...policyOverrides,
                    ubo_threshold_pct: Number(e.target.value) / 100,
                  })
                }
                className="w-full accent-emerald-600 cursor-pointer"
              />
            </label>

            <label className="block">
              <span className="text-xs font-semibold text-slate-600 block mb-1">
                VIX Panic Lock ({policyOverrides.vix_lock_threshold})
              </span>
              <input
                type="range"
                min={18}
                max={35}
                step={1}
                value={policyOverrides.vix_lock_threshold}
                onChange={(e) =>
                  onChangePolicy({
                    ...policyOverrides,
                    vix_lock_threshold: Number(e.target.value),
                  })
                }
                className="w-full accent-emerald-600 cursor-pointer"
              />
            </label>

            <div className="text-xs font-mono-tabular bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Signed Policy Hash</span>
                <button
                  type="button"
                  onClick={() =>
                    onChangePolicy({
                      base_transfer_limit_usd: 250_000,
                      ubo_threshold_pct: 0.25,
                      vix_lock_threshold: 25,
                    })
                  }
                  className="font-sans text-[11px] font-semibold text-emerald-700 hover:text-emerald-800 cursor-pointer"
                >
                  Reset Defaults
                </button>
              </div>
              <span className="text-slate-900 font-semibold truncate block">
                {policyHash}
              </span>
            </div>
          </div>
        )}
      </section>

      {gatewayMode !== "scenarios" ? (
        <LiveRegistryPanel
          mode={gatewayMode}
          apiBase={apiBase}
          policyOverrides={policyOverrides}
          isoSamples={isoSamples}
        />
      ) : (
        <>
      {/* Interactive "Try a Real-World Scenario" Bar */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-900">
            Try a Real-World Scenario
          </h2>
          <span className="text-sm text-slate-500">
            Click any card below to see how VeriFlow protects your business
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {SCENARIO_CARDS.map((card) => {
            const isSelected = activeScenario === card.id;
            const presetMeta = presets[card.presetKey];
            const companyLabel = friendlyCompanyName(
              presetMeta?.receiver_id ?? (card.presetKey === "shell_ring" ? "ENT_264" : "ENT_000"),
              presetMeta?.legal_name
            );
            const jurLabel = friendlyJurisdiction(
              presetMeta?.jurisdiction ?? (card.presetKey === "shell_ring" ? "BVI" : "US")
            );
            return (
              <button
                key={card.id}
                type="button"
                disabled={evaluating}
                onClick={() => onSelectScenario(card.id)}
                className={`soft-card p-5 text-left transition cursor-pointer flex flex-col justify-between gap-3 ${
                  isSelected
                    ? "ring-2 ring-slate-900 border-slate-900"
                    : "hover:border-slate-300 hover:shadow-md"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">
                      {card.title}
                    </span>
                  </div>
                  <p className="text-[15px] text-slate-600 leading-snug">
                    {card.description}
                  </p>
                  <p className="text-xs font-medium text-slate-500">
                    {companyLabel} · {jurLabel}
                  </p>
                </div>

                <div>
                  <span
                    className={`inline-block px-2.5 py-1 rounded-full text-xs font-semibold border ${card.badgeClass}`}
                  >
                    {card.badgeText}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {/* Main Two-Column Executive View */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Verdict + Editable Payment + Technical Proof Drawer */}
        <div className="lg:col-span-6 space-y-6">
          {/* Plain-English Verdict Card */}
          <section className={`rounded-2xl border p-6 space-y-4 ${toneClasses.card}`}>
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-3.5">
                <VerdictIcon className={`w-7 h-7 shrink-0 mt-0.5 ${toneClasses.iconColor}`} />
                <div className="space-y-1">
                  <span
                    className={`inline-block px-3 py-0.5 rounded-full text-xs font-semibold ${toneClasses.badge}`}
                  >
                    {summary.badge}
                  </span>
                  <h3 className={`text-xl font-bold ${toneClasses.title}`}>
                    {summary.headline}
                  </h3>
                </div>
              </div>
              <div className="text-right shrink-0">
                <div className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  Payment Amount
                </div>
                <div className="text-xl font-bold font-mono-tabular text-slate-900">
                  ${intent.amount_usd.toLocaleString("en-US")}
                </div>
              </div>
            </div>

            <p className={`text-base leading-relaxed ${toneClasses.body}`}>
              {summary.explanation}
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2">
              {safetyChecklist.map((item) => (
                <div
                  key={item.label}
                  className="bg-white/85 rounded-xl border border-slate-200/80 px-3.5 py-2.5 flex items-start gap-2.5"
                >
                  {item.ok ? (
                    <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-1" />
                  ) : (
                    <ShieldAlert className="w-4 h-4 text-red-600 shrink-0 mt-1" />
                  )}
                  <div>
                    <div className="text-sm font-semibold text-slate-900">
                      {item.label}
                    </div>
                    <div className="text-xs text-slate-600">
                      {item.ok ? item.okText : item.failText}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Editable Payment Form */}
          <section className="soft-card p-6 space-y-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-semibold text-slate-900">
                  Test Custom Payment Details
                </h3>
                <p className="text-sm text-slate-600">
                  Recipient: {friendlyCompanyName(intent.receiver_id, targetMeta?.legal_name)} (
                  {friendlyJurisdiction(targetMeta?.jurisdiction ?? "US")})
                </p>
              </div>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                onSubmit();
              }}
              className="space-y-4"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block">
                  <span className="text-sm font-medium text-slate-700 block mb-1.5">
                    Payment Amount (USD)
                  </span>
                  <div className="relative">
                    <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500 font-medium">
                      $
                    </span>
                    <input
                      type="number"
                      min={0}
                      step={500}
                      value={intent.amount_usd}
                      onChange={(e) =>
                        onChangeIntent({
                          ...intent,
                          amount_usd: Number(e.target.value) || 0,
                        })
                      }
                      className="soft-input w-full pl-8 font-mono-tabular"
                    />
                  </div>
                </label>

                <label className="block">
                  <span className="text-sm font-medium text-slate-700 block mb-1.5">
                    Payment Purpose
                  </span>
                  <input
                    type="text"
                    value={intent.stated_reason}
                    onChange={(e) =>
                      onChangeIntent({ ...intent, stated_reason: e.target.value })
                    }
                    className="soft-input w-full"
                  />
                </label>
              </div>

              <button
                type="submit"
                disabled={evaluating}
                className="w-full py-3 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white font-semibold text-[15px] transition cursor-pointer"
              >
                {evaluating ? "Checking Payment Safety..." : "Check Payment Safety"}
              </button>
            </form>
          </section>

          {/* Collapsible Technical & Regulator Audit Proof Drawer */}
          {decision && (
            <section className="soft-card overflow-hidden">
              <button
                type="button"
                onClick={() => setDrawerOpen(!drawerOpen)}
                className="w-full px-6 py-4 flex items-center justify-between text-left hover:bg-slate-50 transition cursor-pointer"
              >
                <span className="flex items-center gap-2.5 text-[15px] font-semibold text-slate-800">
                  <Lock className="w-4 h-4 text-slate-500" />
                  Technical &amp; Regulator Audit Proof
                </span>
                <span className="flex items-center gap-1.5 text-sm text-slate-500">
                  {drawerOpen ? "Hide details" : "Inspect cryptographic proof"}
                  {drawerOpen ? (
                    <ChevronUp className="w-4 h-4" />
                  ) : (
                    <ChevronDown className="w-4 h-4" />
                  )}
                </span>
              </button>

              {drawerOpen && (
                <div className="px-6 pb-6 pt-3 border-t border-slate-200 space-y-4 bg-slate-50/70">
                  <div>
                    <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1">
                      <span>SHA-256 Tamper-Evident Receipt</span>
                      <button
                        type="button"
                        onClick={handleCopyHash}
                        className="flex items-center gap-1 text-emerald-700 hover:text-emerald-800 cursor-pointer"
                      >
                        {copiedHash ? (
                          <Check className="w-3.5 h-3.5" />
                        ) : (
                          <Copy className="w-3.5 h-3.5" />
                        )}
                        <span>{copiedHash ? "Copied" : "Copy"}</span>
                      </button>
                    </div>
                    <code className="font-mono-tabular text-xs text-slate-800 bg-white border border-slate-200 rounded-lg p-2.5 block break-all">
                      {decision.audit_receipt_hash}
                    </code>
                  </div>

                  <div>
                    <div className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1">
                      Anonymized Graph Fingerprint (Weisfeiler-Lehman)
                    </div>
                    <code className="font-mono-tabular text-xs text-slate-800 bg-white border border-slate-200 rounded-lg p-2.5 block break-all">
                      {decision.topology_hash}
                    </code>
                  </div>

                  <div className="grid grid-cols-2 gap-3 text-xs font-mono-tabular">
                    <div className="bg-white border border-slate-200 rounded-lg p-2.5">
                      <span className="text-slate-500 block">Triggered Rules</span>
                      <span className="text-slate-900 font-semibold">
                        {decision.triggered_rules.length > 0
                          ? decision.triggered_rules.join(", ")
                          : "NONE"}
                      </span>
                    </div>
                    <div className="bg-white border border-slate-200 rounded-lg p-2.5">
                      <span className="text-slate-500 block">Entity / Macro State</span>
                      <span className="text-slate-900 font-semibold">
                        {decision.cited_evidence.topology.entity_id} · {decision.macro_state}
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </section>
          )}
        </div>

        {/* Right Column: Plain-English "Who Owns This Company?" Diagram */}
        <section className="lg:col-span-6 soft-card p-6 sm:p-8 space-y-6">
          <div>
            <h3 className="text-lg font-semibold text-slate-900">
              Who Owns This Company?
            </h3>
            <p className="text-[15px] text-slate-600 mt-1">
              {ownershipChain.length > 1
                ? `VeriFlow traced ${ownershipChain.length - 1} ownership layers behind this recipient.`
                : "Direct corporate structure and nearby trading connections."}
            </p>
          </div>

          {/* Uncluttered Vertical Ownership Flow */}
          <div className="bg-slate-50 border border-slate-200 rounded-2xl p-5 space-y-3">
            {ownershipChain.map(({ node, stakeLabel }, idx) => {
              const isSelected = inspectedNode?.id === node.id;
              const isDanger =
                node.role === "UBO_OWNER" ||
                node.role === "SHELL_INTERMEDIATE" ||
                node.role === "SANCTIONED";

              const roleBadgeCls =
                node.role === "TARGET"
                  ? "bg-sky-100 text-sky-800"
                  : node.role === "SANCTIONED"
                    ? "bg-red-100 text-red-800"
                    : node.role === "UBO_OWNER" || node.role === "SHELL_INTERMEDIATE"
                      ? "bg-amber-100 text-amber-900"
                      : "bg-emerald-100 text-emerald-800";

              return (
                <div key={node.id} className="space-y-2">
                  {idx > 0 && (
                    <div className="flex items-center justify-center gap-2 text-xs font-semibold text-slate-600">
                      <ArrowDown className="w-4 h-4 text-slate-400" />
                      {stakeLabel && (
                        <span className="px-2.5 py-0.5 rounded-full bg-white border border-slate-200 text-slate-700">
                          Owns {stakeLabel}
                        </span>
                      )}
                    </div>
                  )}

                  <button
                    type="button"
                    onClick={() => setSelectedNodeId(node.id)}
                    className={`w-full rounded-xl border p-4 text-left flex items-center justify-between gap-3 transition cursor-pointer ${
                      isSelected
                        ? "bg-white border-slate-900 ring-1 ring-slate-900 shadow-sm"
                        : isDanger
                          ? "bg-white border-amber-200 hover:border-amber-400"
                          : "bg-white border-slate-200 hover:border-slate-300"
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="h-9 w-9 rounded-lg bg-slate-100 text-slate-700 flex items-center justify-center shrink-0">
                        <Building2 className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-[15px] font-semibold text-slate-900 truncate">
                          {friendlyCompanyName(node.id, node.legal_name)}
                        </div>
                        <div className="text-sm text-slate-500">
                          {friendlyJurisdiction(node.jurisdiction)} · Active {node.age_months} months
                        </div>
                      </div>
                    </div>

                    <span
                      className={`px-2.5 py-1 rounded-full text-xs font-semibold shrink-0 ${roleBadgeCls}`}
                    >
                      {humanRoleLabel(node.role)}
                    </span>
                  </button>
                </div>
              );
            })}

            {directConnections.length > 0 && (
              <div className="pt-3 border-t border-slate-200 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Nearby Connected Entities
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {directConnections.map((peer) => (
                    <button
                      key={peer.id}
                      type="button"
                      onClick={() => setSelectedNodeId(peer.id)}
                      className={`rounded-xl border p-3 text-left transition cursor-pointer ${
                        peer.is_sanctioned
                          ? "bg-red-50 border-red-200 hover:border-red-400"
                          : "bg-white border-slate-200 hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-slate-900 truncate">
                          {friendlyCompanyName(peer.id, peer.legal_name)}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-xs font-semibold shrink-0 ${
                            peer.is_sanctioned
                              ? "bg-red-600 text-white"
                              : "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {peer.is_sanctioned ? "Sanctioned" : friendlyJurisdiction(peer.jurisdiction)}
                        </span>
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        {friendlyJurisdiction(peer.jurisdiction)} · Risk: {peer.risk_tier.toLowerCase()}
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {inspectedNode && (
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-4 text-sm">
              <div>
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Selected Company Profile
                </div>
                <div className="font-semibold text-slate-900 mt-0.5">
                  {friendlyCompanyName(inspectedNode.id, inspectedNode.legal_name)}
                </div>
              </div>
              <div className="flex flex-wrap gap-6">
                <div>
                  <span className="text-xs text-slate-500 block">Registered In</span>
                  <span className="font-semibold text-slate-900">
                    {friendlyJurisdiction(inspectedNode.jurisdiction)}
                  </span>
                </div>
                <div>
                  <span className="text-xs text-slate-500 block">Operating History</span>
                  <span className="font-semibold text-slate-900">
                    {inspectedNode.age_months} months
                  </span>
                </div>
                <div>
                  <span className="text-xs text-slate-500 block">Sanctions Match</span>
                  <span
                    className={`font-semibold ${
                      inspectedNode.is_sanctioned ? "text-red-600" : "text-emerald-700"
                    }`}
                  >
                    {inspectedNode.is_sanctioned ? "Yes — Restricted" : "Clean"}
                  </span>
                </div>
              </div>
            </div>
          )}
        </section>
      </div>
        </>
      )}
    </div>
  );
}
