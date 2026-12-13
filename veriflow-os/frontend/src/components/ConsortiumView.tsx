import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Lock,
  Network,
  ShieldCheck,
  ShieldOff,
  XCircle,
} from "lucide-react";
import type { ConsortiumScenario, ConsortiumSimulateResponse } from "../types";

interface ConsortiumViewProps {
  apiBase: string;
}

const FALLBACK_SCENARIOS: ConsortiumScenario[] = [
  {
    scenario_id: "shell_layering_ring",
    title: "3-Hop Offshore Shell Layering Ring",
    typology: "HIDDEN_UBO_SHELL_RING",
    risk_summary:
      "Same 3-layer shell structure observed in London and reused under different legal names in New York.",
  },
  {
    scenario_id: "mule_fan_out_ring",
    title: "APP Fraud Rapid Mule Fan-Out Network",
    typology: "MULE_FAN_OUT_VELOCITY",
    risk_summary:
      "Coordinated Authorized Push Payment (APP) mule collector fanning out sweeps across new accounts.",
  },
  {
    scenario_id: "sanctions_corridor_hop",
    title: "Sanctions-Adjacent Trade Transit Conduit",
    typology: "SANCTIONS_CORRIDOR_PROXIMITY",
    risk_summary:
      "Second-hop intermediary routing funds through a designated clearing conduit.",
  },
];

export function ConsortiumView({ apiBase }: ConsortiumViewProps) {
  const [scenarios, setScenarios] = useState<ConsortiumScenario[]>(FALLBACK_SCENARIOS);
  const [scenarioId, setScenarioId] = useState<string>("shell_layering_ring");
  const [relayEnabled, setRelayEnabled] = useState<boolean>(true);
  const [data, setData] = useState<ConsortiumSimulateResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    fetch(`${apiBase}/api/consortium/scenarios`)
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => {
        if (body?.scenarios?.length) setScenarios(body.scenarios);
      })
      .catch(() => {});
  }, [apiBase]);

  const simulate = useCallback(
    async (sid: string, relay: boolean) => {
      setLoading(true);
      try {
        const res = await fetch(`${apiBase}/api/consortium/simulate`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scenario_id: sid, relay_enabled: relay }),
        });
        if (!res.ok) throw new Error("Failed consortium simulation");
        setData(await res.json());
      } catch {
        // Ignore transient network errors
      } finally {
        setLoading(false);
      }
    },
    [apiBase]
  );

  useEffect(() => {
    simulate(scenarioId, relayEnabled);
  }, [scenarioId, relayEnabled, simulate]);

  const blocked = data?.bank_b.verdict === "BLOCK";

  return (
    <div className="space-y-6">
      <section className="soft-card p-6 sm:p-8 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl space-y-1.5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-700">
              <Network className="w-4 h-4" />
              Cross-Bank Zero-PII Threat Intelligence
            </div>
            <h2 className="text-xl font-bold text-slate-900">
              Share Topology Fingerprints Without Exposing Customer Names
            </h2>
            <p className="text-[15px] text-slate-600">
              In this simulated relay demo, VeriFlow converts graph structures into anonymized Weisfeiler-Lehman hashes so a second institution sees matching topology patterns without receiving plaintext names or account numbers. This prototype shows hash matching only, not a regulatory certification.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setRelayEnabled(!relayEnabled)}
            className={`px-5 py-3 rounded-xl border font-semibold text-sm flex items-center gap-2.5 transition cursor-pointer shrink-0 ${
              relayEnabled
                ? "bg-emerald-600 border-emerald-600 text-white hover:bg-emerald-700"
                : "bg-slate-200 border-slate-300 text-slate-800 hover:bg-slate-300"
            }`}
          >
            {relayEnabled ? <ShieldCheck className="w-4 h-4" /> : <ShieldOff className="w-4 h-4" />}
            <span>Consortium Relay: {relayEnabled ? "ON (Protected)" : "OFF (Bank Silos)"}</span>
          </button>
        </div>

        <div className="flex flex-wrap gap-2.5 pt-2 border-t border-slate-100">
          {scenarios.map((sc) => (
            <button
              key={sc.scenario_id}
              type="button"
              disabled={loading}
              onClick={() => setScenarioId(sc.scenario_id)}
              className={`px-4 py-2.5 rounded-xl border text-left transition cursor-pointer ${
                scenarioId === sc.scenario_id
                  ? "bg-slate-900 border-slate-900 text-white"
                  : "bg-slate-50 border-slate-200 text-slate-700 hover:border-slate-300"
              }`}
            >
              <div className="text-sm font-semibold">{sc.title}</div>
              <div className="text-xs opacity-75 font-mono-tabular">{sc.typology}</div>
            </button>
          ))}
        </div>
      </section>

      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
          {/* Bank A — Private Silo */}
          <section className="lg:col-span-4 soft-card p-6 space-y-4 flex flex-col justify-between">
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="px-2.5 py-1 rounded-full bg-slate-100 text-slate-800 text-xs font-semibold">
                  {data.bank_a.region} · Private Ledger
                </span>
                <span className="px-2.5 py-1 rounded-full bg-red-100 text-red-800 text-xs font-semibold">
                  {data.bank_a.verdict}ED AT SOURCE
                </span>
              </div>
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <Building2 className="w-5 h-5 text-slate-600" />
                {data.bank_a.institution}
              </h3>
              <p className="text-xs font-medium text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                Caught: {data.bank_a.detected_rule}
              </p>

              <div className="space-y-2 text-xs bg-slate-50 border border-slate-200 rounded-xl p-3.5">
                <div>
                  <span className="text-slate-500">Beneficiary (Private PII):</span>{" "}
                  <span className="font-semibold text-slate-900">{data.bank_a.receiver_name}</span>
                </div>
                <div>
                  <span className="text-slate-500">Account / IBAN:</span>{" "}
                  <span className="font-mono-tabular text-slate-800">{data.bank_a.receiver_iban}</span>
                </div>
                <div>
                  <span className="text-slate-500">Amount / Wire:</span>{" "}
                  <span className="font-mono-tabular text-slate-800">
                    {data.bank_a.amount_display} ({data.bank_a.wire_id})
                  </span>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-slate-500 uppercase">
                  Local Criminal Subgraph ({data.bank_a.nodes.length} entities)
                </div>
                {data.bank_a.nodes.map((n) => (
                  <div
                    key={n.id}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs flex items-center justify-between bg-white"
                  >
                    <span className="font-medium text-slate-800 truncate">{n.label}</span>
                    <span className="text-slate-500 font-mono-tabular shrink-0">{n.meta}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="pt-3 border-t border-slate-200 text-xs font-mono-tabular">
              <span className="text-slate-500 block">Bank A Structural Fingerprint</span>
              <span className="text-slate-900 font-semibold break-all">{data.bank_a.wl_hash}</span>
            </div>
          </section>

          {/* Center Zero-PII Relay */}
          <section className="lg:col-span-4 rounded-2xl border-2 border-slate-900 bg-slate-900 text-white p-6 space-y-4 flex flex-col justify-between">
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/20 text-emerald-300 text-xs font-semibold">
                  <Lock className="w-3.5 h-3.5" />
                  Zero-PII Consortium Signal
                </span>
                <ArrowRight className="w-5 h-5 text-slate-400 hidden lg:block" />
              </div>

              <div>
                <h3 className="text-lg font-bold">
                  {relayEnabled ? "Live Anonymized Broadcast" : "Consortium Relay Disabled"}
                </h3>
                <p className="text-sm text-slate-300 mt-1">
                  {relayEnabled
                    ? "Only the structural Weisfeiler-Lehman hash and Merkle anchor cross institutional boundaries."
                    : "With the relay disabled, Bank B has zero visibility into Bank A's blocked attack."}
                </p>
              </div>

              <div className="rounded-xl bg-slate-800/90 border border-slate-700 p-4 space-y-2.5 text-xs font-mono-tabular">
                <div>
                  <span className="text-slate-400 block">WL_TOPOLOGY_SIGNATURE</span>
                  <span className="text-emerald-300 font-semibold break-all">
                    {data.relay_packet.wl_topology_signature}
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-1">
                  <div>
                    <span className="text-slate-400 block">PII FIELDS SHARED</span>
                    <span className="text-emerald-400 font-bold text-sm">
                      {data.relay_packet.pii_fields_transmitted}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">HASH ISOMORPHISM</span>
                    <span className="text-emerald-400 font-bold text-sm">
                      {data.exact_hash_match ? "EXACT MATCH" : "MISMATCH"}
                    </span>
                  </div>
                </div>
                <div>
                  <span className="text-slate-400 block mb-1">NEVER TRANSMITTED (REDACTED)</span>
                  <div className="flex flex-wrap gap-1.5">
                    {data.relay_packet.redacted_fields.map((field) => (
                      <span
                        key={field}
                        className="px-2 py-0.5 rounded bg-slate-700 text-slate-200"
                      >
                        {field}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            <div className="pt-3 border-t border-slate-700 text-xs text-slate-300 flex items-center justify-between font-mono-tabular">
              <span>Merkle Anchor</span>
              <span>{data.relay_packet.merkle_anchor}...</span>
            </div>
          </section>

          {/* Bank B — Pre-Settlement Interception */}
          <section
            className={`lg:col-span-4 rounded-2xl border p-6 space-y-4 flex flex-col justify-between ${
              blocked
                ? "bg-emerald-50/70 border-emerald-300"
                : "bg-red-50 border-red-300"
            }`}
          >
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="px-2.5 py-1 rounded-full bg-white border border-slate-200 text-slate-800 text-xs font-semibold">
                  {data.bank_b.region} · Pre-Settlement
                </span>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 ${
                    blocked ? "bg-emerald-600 text-white" : "bg-red-600 text-white"
                  }`}
                >
                  {blocked ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
                  {data.bank_b.verdict === "BLOCK" ? "INTERCEPTED" : "MISSED (APPROVED)"}
                </span>
              </div>

              <h3 className="text-lg font-bold text-slate-900">{data.bank_b.institution}</h3>

              <div className="rounded-xl bg-white border border-slate-200 p-3.5 space-y-1">
                <div className="text-sm font-bold text-slate-900">{data.bank_b.headline}</div>
                <p className="text-xs text-slate-600 leading-relaxed">{data.bank_b.reason}</p>
              </div>

              <div className="space-y-2 text-xs bg-white border border-slate-200 rounded-xl p-3.5">
                <div>
                  <span className="text-slate-500">Completely Different Name:</span>{" "}
                  <span className="font-semibold text-slate-900">{data.bank_b.receiver_name}</span>
                </div>
                <div>
                  <span className="text-slate-500">Different Account:</span>{" "}
                  <span className="font-mono-tabular text-slate-800">{data.bank_b.receiver_iban}</span>
                </div>
                <div>
                  <span className="text-slate-500">Wire Amount:</span>{" "}
                  <span className="font-mono-tabular text-slate-800">
                    {data.bank_b.amount_display} ({data.bank_b.wire_id})
                  </span>
                </div>
              </div>

              <div className="space-y-1.5">
                {data.bank_b.nodes.map((n) => (
                  <div
                    key={n.id}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs flex items-center justify-between bg-white"
                  >
                    <span className="font-medium text-slate-800 truncate">{n.label}</span>
                    <span className="text-slate-500 font-mono-tabular shrink-0">{n.meta}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="pt-3 border-t border-slate-200/80 text-xs font-mono-tabular">
              <span className="text-slate-600 block">
                Bank B WL Hash ({data.exact_hash_match ? "Identical to Bank A" : "Local"})
              </span>
              <span className="text-slate-900 font-semibold break-all">{data.bank_b.wl_hash}</span>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
