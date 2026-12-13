import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  Building2,
  CheckCircle2,
  FileCode2,
  Globe,
  Search,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type {
  Iso20022Sample,
  PolicyOverrides,
  RegistryScreenResponse,
} from "../types";

interface LiveRegistryPanelProps {
  mode: "registry" | "iso20022";
  apiBase: string;
  policyOverrides: PolicyOverrides;
  isoSamples: Record<string, Iso20022Sample>;
}

const QUICK_ENTITIES = [
  { label: "HSBC BANK PLC", tag: "UK Regulated" },
  { label: "STRIPE PAYMENTS COMPANY", tag: "US FinTech" },
  { label: "Gazprom Austria GmbH", tag: "OFAC Parent" },
  { label: "Sberbank Europe AG", tag: "Inactive + Sanctioned" },
  { label: "MERIDIAN OFFSHORE HOLDINGS LTD", tag: "3-Hop Shell" },
];

export function LiveRegistryPanel({
  mode,
  apiBase,
  policyOverrides,
  isoSamples,
}: LiveRegistryPanelProps) {
  const [query, setQuery] = useState("HSBC BANK PLC");
  const [amountUsd, setAmountUsd] = useState(48_500);
  const [xmlKey, setXmlKey] = useState("offshore_shell_sepa");
  const [xmlPayload, setXmlPayload] = useState(
    isoSamples.offshore_shell_sepa?.xml ?? ""
  );
  const xmlInitialized = useRef(Boolean(isoSamples.offshore_shell_sepa?.xml));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RegistryScreenResponse | null>(null);

  useEffect(() => {
    if (!xmlInitialized.current && isoSamples[xmlKey]?.xml) {
      setXmlPayload(isoSamples[xmlKey].xml);
      xmlInitialized.current = true;
    }
  }, [isoSamples, xmlKey]);

  const runRegistryScreen = async (targetQuery?: string) => {
    const q = (targetQuery ?? query).trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/registry/screen`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: q,
          amount_usd: amountUsd,
          policy_overrides: policyOverrides,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail ?? "Registry lookup failed");
      }
      setResult(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Screening failed");
    } finally {
      setLoading(false);
    }
  };

  const runIsoEvaluate = async (customXml?: string) => {
    const payload = customXml ?? xmlPayload;
    if (!payload.trim()) {
      setError("Please paste an ISO 20022 XML payload or select a sample wire.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/iso20022/evaluate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          xml_payload: payload,
          policy_overrides: policyOverrides,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail ?? "Invalid ISO 20022 payload");
      }
      setResult(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "ISO 20022 parsing failed");
    } finally {
      setLoading(false);
    }
  };

  const verdict = result?.decision.decision;
  const badgeStyle =
    verdict === "APPROVE"
      ? "bg-emerald-600 text-white"
      : verdict === "ESCALATE"
        ? "bg-amber-600 text-white"
        : "bg-red-600 text-white";

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div className="lg:col-span-6 soft-card p-6 space-y-5">
        {mode === "registry" ? (
          <>
            <div className="space-y-1">
              <h3 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
                <Globe className="w-5 h-5 text-emerald-600" />
                Live Global Registry &amp; OFAC 50% Rule Screening
              </h3>
              <p className="text-sm text-slate-600">
                Queries the live GLEIF Legal Entity Identifier (LEI) directory, resolves direct &amp; ultimate parent entities, and enforces OFAC 50% parent contagion before money settles.
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              {QUICK_ENTITIES.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => {
                    setQuery(item.label);
                    runRegistryScreen(item.label);
                  }}
                  className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition cursor-pointer ${
                    query === item.label
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-slate-50 text-slate-700 border-slate-200 hover:border-slate-300"
                  }`}
                >
                  {item.label} · <span className="opacity-75">{item.tag}</span>
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                runRegistryScreen();
              }}
              className="space-y-4"
            >
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <label className="sm:col-span-2 block">
                  <span className="text-sm font-medium text-slate-700 block mb-1.5">
                    Legal Entity Name or 20-Char LEI
                  </span>
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="e.g. HSBC BANK PLC or MP6I5ZYZBEU3UXPYFY54"
                    className="soft-input w-full"
                  />
                </label>
                <label className="block">
                  <span className="text-sm font-medium text-slate-700 block mb-1.5">
                    Wire Amount (USD)
                  </span>
                  <input
                    type="number"
                    min={0}
                    step={500}
                    value={amountUsd}
                    onChange={(e) => setAmountUsd(Number(e.target.value) || 0)}
                    className="soft-input w-full font-mono-tabular"
                  />
                </label>
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white font-semibold text-[15px] flex items-center justify-center gap-2 cursor-pointer"
              >
                <Search className="w-4 h-4" />
                <span>
                  {loading
                    ? "Querying GLEIF & Screening Sanctions..."
                    : "Screen Real Entity Pre-Settlement"}
                </span>
              </button>
            </form>
          </>
        ) : (
          <>
            <div className="space-y-1">
              <h3 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
                <FileCode2 className="w-5 h-5 text-emerald-600" />
                ISO 20022 pacs.008 XML Instant-Rail Screening
              </h3>
              <p className="text-sm text-slate-600">
                Inspects bank payment messages (FedNow / UK FPS / SEPA Instant / SWIFT CBPR+) in milliseconds and flags hidden parent risk before clearing.
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              {Object.entries(isoSamples).map(([key, sample]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => {
                    xmlInitialized.current = true;
                    setXmlKey(key);
                    setXmlPayload(sample.xml);
                    runIsoEvaluate(sample.xml);
                  }}
                  className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition cursor-pointer ${
                    xmlKey === key
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-slate-50 text-slate-700 border-slate-200 hover:border-slate-300"
                  }`}
                >
                  {sample.label}
                </button>
              ))}
            </div>

            <textarea
              rows={8}
              value={xmlPayload}
              onChange={(e) => {
                xmlInitialized.current = true;
                setXmlPayload(e.target.value);
              }}
              placeholder="Paste ISO 20022 pacs.008 XML payload here..."
              className="soft-input w-full font-mono-tabular text-xs leading-relaxed"
              aria-label="ISO 20022 pacs.008 XML Payload"
            />

            <button
              type="button"
              disabled={loading}
              onClick={() => runIsoEvaluate()}
              className="w-full py-3 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white font-semibold text-[15px] cursor-pointer"
            >
              {loading ? "Parsing & Screening XML..." : "Screen ISO 20022 pacs.008 Wire"}
            </button>
          </>
        )}

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {error}
          </div>
        )}
      </div>

      {/* Right Column: Live Screening Verdict + Corporate Ownership Tree */}
      <div className="lg:col-span-6 soft-card p-6 space-y-5">
        {!result ? (
          <div className="py-12 text-center space-y-2">
            <p className="text-base font-semibold text-slate-800">
              {mode === "registry"
                ? "Click a company chip or enter any Legal Name / LEI to run a live screening check."
                : "Click an ISO 20022 sample wire or paste pacs.008 XML to inspect it pre-settlement."}
            </p>
            <p className="text-sm text-slate-500">
              VeriFlow resolves parent hierarchies, checks OFAC 50% Rule contagion, and seals a zero-PII graph signature.
            </p>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-slate-200">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className={`px-3 py-0.5 rounded-full text-xs font-semibold ${badgeStyle}`}>
                    {result.decision.decision}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-mono-tabular">
                    {result.source_mode === "gleif_live"
                      ? "LIVE GLEIF API"
                      : result.source_mode === "fallback_cache"
                        ? "VERIFIED CACHE"
                        : "DIRECT SCREENING"}{" "}
                    · {result.latency_ms}ms
                  </span>
                </div>
                <h4 className="text-lg font-bold text-slate-900">
                  {result.entity.legal_name}
                </h4>
                <p className="text-xs font-mono-tabular text-slate-500">
                  LEI: {result.entity.lei} · Jurisdiction: {result.entity.jurisdiction} · Status:{" "}
                  {result.entity.status}
                </p>
              </div>
              {verdict === "APPROVE" ? (
                <CheckCircle2 className="w-7 h-7 text-emerald-600 shrink-0" />
              ) : (
                <XCircle className="w-7 h-7 text-red-600 shrink-0" />
              )}
            </div>

            {result.parsed_wire && (
              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 grid grid-cols-2 gap-2 text-xs">
                <div>
                  <span className="text-slate-500 block">Debtor</span>
                  <span className="font-semibold text-slate-900">
                    {result.parsed_wire.debtor_name}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Settlement Amount</span>
                  <span className="font-semibold font-mono-tabular text-slate-900">
                    ${result.parsed_wire.amount.toLocaleString("en-US")} {result.parsed_wire.currency}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Creditor BIC / Country</span>
                  <span className="font-mono-tabular text-slate-800">
                    {result.parsed_wire.creditor_bic || "N/A"} · {result.parsed_wire.creditor_country}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">MsgId</span>
                  <span className="font-mono-tabular text-slate-800">{result.parsed_wire.msg_id}</span>
                </div>
              </div>
            )}

            {result.sanctions_matches.length > 0 && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-3.5 space-y-1.5">
                <div className="flex items-center gap-2 text-sm font-semibold text-red-900">
                  <ShieldAlert className="w-4 h-4 text-red-600" />
                  Watchlist / Sanctions Contagion Hits ({result.sanctions_matches.length})
                </div>
                {result.sanctions_matches.map((hit, i) => (
                  <div key={i} className="text-xs text-red-800">
                    <span className="font-semibold">{hit.entity}</span> — {hit.program} (
                    <span className="font-mono-tabular">{hit.matched_term}</span>)
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Resolved Corporate Ownership Lineage ({result.ownership_chain.length} nodes)
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 space-y-2">
                {result.ownership_chain.map((node, idx) => (
                  <div key={`${node.lei}-${idx}`} className="space-y-2">
                    {idx > 0 && (
                      <div className="flex justify-center">
                        <ArrowDown className="w-4 h-4 text-slate-400" />
                      </div>
                    )}
                    <div
                      className={`rounded-lg border p-3 flex items-center justify-between gap-3 bg-white ${
                        node.is_sanctioned ? "border-red-300 bg-red-50/50" : "border-slate-200"
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <Building2 className="w-4 h-4 text-slate-500 shrink-0" />
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-slate-900 truncate">
                            {node.legal_name}
                          </div>
                          <div className="text-xs text-slate-500 font-mono-tabular">
                            {node.jurisdiction} · {node.lei || "UNREGISTERED"}
                          </div>
                        </div>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full text-xs font-semibold shrink-0 ${
                          node.is_sanctioned
                            ? "bg-red-100 text-red-800"
                            : node.relationship === "TARGET"
                              ? "bg-sky-100 text-sky-800"
                              : "bg-amber-100 text-amber-900"
                        }`}
                      >
                        {node.is_sanctioned ? "SANCTIONED PARENT" : node.relationship}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-mono-tabular">
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <span className="text-slate-500 block">Triggered Policy Rules</span>
                <span className="font-semibold text-slate-900">
                  {result.decision.triggered_rules.length > 0
                    ? result.decision.triggered_rules.join(", ")
                    : "NONE"}
                </span>
              </div>
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                <span className="text-slate-500 block">Zero-PII WL Fingerprint</span>
                <span className="font-semibold text-slate-900 truncate block">
                  {result.decision.topology_hash}
                </span>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
