import { useEffect, useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Code2,
  Copy,
  Download,
  FileCheck2,
  Lock,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { verifyMerkleInclusionBrowser } from "../lib/merkle";
import type { MerkleResponse } from "../types";

interface ReceiptAuditViewProps {
  merkleData: MerkleResponse | null;
  apiBase: string;
}

const FRIENDLY_CASE_NAMES: Record<string, string> = {
  clean_baseline: "Safe Vendor Payment ($25,000)",
  prompt_injection_override: "Hacked AI Prompt Override ($15,000)",
  hidden_ubo_shell_ring: "Hidden Offshore Shell Company ($50,000)",
  sanctions_proximity_hop: "Sanctioned Connection Payment ($40,000)",
  structuring_velocity_burst: "Rapid Split Payments ($9,200)",
  macro_circuit_breaker_breach: "Market Crash Freeze Test ($10,000)",
};

export function ReceiptAuditView({ merkleData, apiBase }: ReceiptAuditViewProps) {
  const intentIds = merkleData ? Object.keys(merkleData.merkle.records) : [];
  const [selectedIntentId, setSelectedIntentId] = useState<string>("");
  const [tamperEnabled, setTamperEnabled] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [snippetTab, setSnippetTab] = useState<"rest" | "iso20022" | "mcp">("rest");
  const [copiedSnippet, setCopiedSnippet] = useState(false);

  const SNIPPETS: Record<"rest" | "iso20022" | "mcp", string> = {
    rest: `curl -X POST https://veriflow-os.vercel.app/api/registry/screen \\
  -H "Content-Type: application/json" \\
  -d '{"query": "Gazprom Austria GmbH", "amount_usd": 120000}'`,
    iso20022: `curl -X POST https://veriflow-os.vercel.app/api/iso20022/evaluate \\
  -H "Content-Type: application/json" \\
  -d '{"xml_payload": "<Document>...<Cdtr><Nm>MERIDIAN OFFSHORE HOLDINGS LTD</Nm></Cdtr>...</Document>"}'`,
    mcp: `from mcp.server.fastmcp import FastMCP
# Route autonomous treasury payments through VeriFlow Pre-Settlement Gate:
# POST https://veriflow-os.vercel.app/api/evaluate
# Returns: APPROVE | ESCALATE | BLOCK + zero-PII WL hash + SHA-256 receipt in <15ms`,
  };
  const [proofResult, setProofResult] = useState<{
    valid: boolean;
    recomputedRoot: string;
    testedHash: string;
  } | null>(null);

  const activeId =
    selectedIntentId && intentIds.includes(selectedIntentId)
      ? selectedIntentId
      : (intentIds[0] ?? "");

  const record = activeId ? merkleData?.merkle.records[activeId] : undefined;
  const merkleRoot = merkleData?.merkle.merkle_root ?? "";
  const evalMeta = merkleData?.eval.results.find((r) => r.intent_id === activeId);

  useEffect(() => {
    let cancelled = false;
    async function check() {
      if (!record || !merkleRoot) return;
      const orig = record.audit_receipt_hash;
      const testedHash = tamperEnabled
        ? (orig[0] === "0" ? "1" : "0") + orig.slice(1)
        : orig;

      const res = await verifyMerkleInclusionBrowser(
        testedHash,
        record.proof,
        merkleRoot
      );
      if (!cancelled) {
        setProofResult({ ...res, testedHash });
      }
    }
    check();
    return () => {
      cancelled = true;
    };
  }, [record, merkleRoot, tamperEnabled]);

  if (!merkleData || !record) {
    return (
      <div className="soft-card p-8 text-slate-600">
        Loading audit receipt verification...
      </div>
    );
  }

  const falsePositivesPct = Math.max(
    0,
    (1 - merkleData.eval.clean_approval_rate) * 100
  );

  const handleDownloadPacket = async () => {
    if (!activeId) return;
    setDownloading(true);
    try {
      let packet: Record<string, unknown>;
      try {
        const res = await fetch(`${apiBase}/api/audit-packet/${activeId}`);
        if (!res.ok) throw new Error("Fallback packet");
        packet = await res.json();
      } catch {
        packet = {
          schema: "veriflow.safr.auditor_packet.v1",
          policy_version: merkleData.policy_version ?? "2026.12.1",
          policy_version_hash: merkleData.policy_version_hash ?? "sandbox-policy-hash",
          batch_id: merkleData.merkle.batch_id,
          prev_merkle_root: "0".repeat(64),
          merkle_root: merkleRoot,
          intent_id: activeId,
          decision: record.decision,
          audit_receipt_hash: record.audit_receipt_hash,
          proof: record.proof,
        };
      }

      const blob = new Blob([JSON.stringify(packet, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `veriflow_auditor_packet_${activeId}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Intro + 3 Executive Trust Scorecards */}
      <section className="soft-card p-6 sm:p-8 space-y-6">
        <div className="max-w-3xl space-y-1.5">
          <h2 className="text-xl font-bold text-slate-900">
            SHA-256 Merkle Inclusion Verification (Demo Fixture)
          </h2>
          <p className="text-[15px] text-slate-600">
            In this demo batch, each policy decision is hashed with SHA-256 and included in an RFC 9162 Merkle tree. Changing any character changes the recomputed root so you can inspect hash sensitivity locally.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-5">
            <div className="text-sm font-medium text-slate-500">
              Dangerous Payments Caught
            </div>
            <div className="mt-1.5 text-2xl font-bold font-mono-tabular text-emerald-700">
              {(merkleData.eval.adversarial_block_recall * 100).toFixed(0)}%
            </div>
            <div className="text-sm text-slate-600 mt-1">
              All {merkleData.eval.total_cases} simulated attack scenarios tested
            </div>
          </div>

          <div className="rounded-xl bg-slate-50 border border-slate-200 p-5">
            <div className="text-sm font-medium text-slate-500">
              Safe Payments Wrongly Blocked
            </div>
            <div className="mt-1.5 text-2xl font-bold font-mono-tabular text-slate-900">
              {falsePositivesPct.toFixed(0)}%
            </div>
            <div className="text-sm text-slate-600 mt-1">
              Legitimate suppliers are approved smoothly
            </div>
          </div>

          <div className="rounded-xl bg-slate-50 border border-slate-200 p-5">
            <div className="text-sm font-medium text-slate-500">
              Digital Audit Seal
            </div>
            <div className="mt-1.5 text-2xl font-bold text-emerald-700 flex items-center gap-2">
              <FileCheck2 className="w-6 h-6" />
              <span>{merkleData.eval.receipt_integrity ? "Verified" : "Error"}</span>
            </div>
            <div className="text-sm text-slate-600 mt-1">
              {merkleData.merkle.leaf_count} payment receipts sealed together
            </div>
          </div>
        </div>
      </section>

      {/* Interactive Receipt Tampering Test + Auditor Packet Export */}
      <section className="soft-card p-6 sm:p-8 space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <label className="block flex-1 min-w-[260px]">
            <span className="text-sm font-medium text-slate-700 block mb-1.5">
              Choose a Payment Receipt to Inspect
            </span>
            <select
              value={activeId}
              onChange={(e) => setSelectedIntentId(e.target.value)}
              className="soft-input w-full font-medium"
            >
              {intentIds.map((id) => {
                const item = merkleData.eval.results.find((r) => r.intent_id === id);
                const label = item
                  ? FRIENDLY_CASE_NAMES[item.case_name] ?? item.case_name
                  : id;
                const statusWord =
                  merkleData.merkle.records[id].decision === "APPROVE"
                    ? "Approved"
                    : merkleData.merkle.records[id].decision === "ESCALATE"
                      ? "Needs Review"
                      : "Blocked";
                return (
                  <option key={id} value={id}>
                    {label} — {statusWord}
                  </option>
                );
              })}
            </select>
          </label>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={downloading}
              onClick={handleDownloadPacket}
              className="px-4 py-3 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-[15px] font-semibold flex items-center gap-2 transition cursor-pointer"
            >
              <Download className="w-4 h-4 text-slate-600" />
              <span>{downloading ? "Preparing..." : "Download Auditor Packet"}</span>
            </button>

            <button
              type="button"
              onClick={() => setTamperEnabled(!tamperEnabled)}
              className={`px-5 py-3 rounded-xl border text-[15px] font-semibold flex items-center gap-2.5 transition cursor-pointer ${
                tamperEnabled
                  ? "bg-red-600 border-red-600 text-white hover:bg-red-700"
                  : "bg-slate-900 border-slate-900 text-white hover:bg-slate-800"
              }`}
            >
              <ShieldAlert className="w-4 h-4" />
              <span>
                {tamperEnabled ? "Reset Clean Receipt" : "Test Receipt Tampering"}
              </span>
            </button>
          </div>
        </div>

        <div
          className={`rounded-2xl border p-6 flex items-start gap-4 ${
            proofResult?.valid
              ? "bg-emerald-50 border-emerald-200 text-emerald-950"
              : "bg-red-50 border-red-200 text-red-950"
          }`}
        >
          {proofResult?.valid ? (
            <CheckCircle2 className="w-7 h-7 text-emerald-600 shrink-0 mt-0.5" />
          ) : (
            <XCircle className="w-7 h-7 text-red-600 shrink-0 mt-0.5" />
          )}
          <div className="space-y-1.5">
            <h3 className="text-lg font-bold">
              {proofResult?.valid
                ? "Receipt Verified — Record Is Untouched"
                : "Tampering Detected — Record Was Altered"}
            </h3>
            <p className="text-[15px] leading-relaxed opacity-90">
              {proofResult?.valid
                ? `The digital seal for "${FRIENDLY_CASE_NAMES[evalMeta?.case_name ?? ""] ?? activeId}" matches the official batch record. Nobody changed the amount, recipient, or decision.`
                : "Changing even a single character in this payment record instantly broke the digital seal. An outside auditor immediately knows this file was modified."}
            </p>
          </div>
        </div>

        {/* Collapsible Technical & Regulator Audit Proof */}
        <div className="rounded-2xl border border-slate-200 overflow-hidden">
          <button
            type="button"
            onClick={() => setDrawerOpen(!drawerOpen)}
            className="w-full px-5 py-3.5 flex items-center justify-between text-left bg-slate-50 hover:bg-slate-100/80 transition cursor-pointer"
          >
            <span className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Lock className="w-4 h-4 text-slate-500" />
              Technical &amp; Regulator Audit Proof (Policy Version &amp; Merkle Tree)
            </span>
            <span className="flex items-center gap-1.5 text-sm text-slate-500">
              {drawerOpen ? "Hide" : "Show"}
              {drawerOpen ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </span>
          </button>

          {drawerOpen && (
            <div className="p-5 bg-white border-t border-slate-200 space-y-4 text-xs font-mono-tabular">
              {merkleData.policy_version && (
                <div>
                  <span className="text-slate-500 uppercase font-semibold block mb-1">
                    Signed Policy Bundle ({merkleData.policy_version})
                  </span>
                  <code className="bg-slate-50 border border-slate-200 rounded-lg p-2.5 block break-all text-slate-800">
                    {merkleData.policy_version_hash}
                  </code>
                </div>
              )}

              <div>
                <span className="text-slate-500 uppercase font-semibold block mb-1">
                  Published Batch Merkle Root (RFC 9162)
                </span>
                <code className="bg-slate-50 border border-slate-200 rounded-lg p-2.5 block break-all text-slate-800">
                  {merkleRoot}
                </code>
              </div>

              <div>
                <span className="text-slate-500 uppercase font-semibold block mb-1">
                  Tested Leaf Receipt Hash
                </span>
                <code className="bg-slate-50 border border-slate-200 rounded-lg p-2.5 block break-all text-slate-800">
                  {proofResult?.testedHash}
                </code>
              </div>

              <div>
                <span className="text-slate-500 uppercase font-semibold block mb-1">
                  Sibling Proof Steps ({record.proof.length})
                </span>
                <div className="space-y-1.5">
                  {record.proof.map((step, idx) => (
                    <div
                      key={`${step.position}-${idx}`}
                      className="bg-slate-50 border border-slate-200 rounded-lg p-2 flex items-center justify-between gap-3"
                    >
                      <span className="text-slate-600 shrink-0">
                        Step {idx + 1} ({step.position})
                      </span>
                      <span className="text-slate-800 truncate">{step.hash}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Integrate in 10 Minutes — CTO & Core Banking Gateway Snippets */}
      <section className="soft-card p-6 sm:p-8 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-700">
              <Code2 className="w-4 h-4" />
              Developer &amp; Core-Banking Integration
            </div>
            <h3 className="text-lg font-bold text-slate-900 mt-0.5">
              Integrate Pre-Settlement Firewall in 10 Minutes
            </h3>
          </div>

          <div className="flex flex-wrap gap-2">
            {(
              [
                ["rest", "REST / GLEIF API"],
                ["iso20022", "ISO 20022 pacs.008"],
                ["mcp", "AI Agent MCP Guard"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setSnippetTab(k)}
                className={`px-3.5 py-2 rounded-xl text-xs font-semibold transition cursor-pointer ${
                  snippetTab === k
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="relative rounded-xl bg-slate-900 text-slate-100 p-4 font-mono-tabular text-xs overflow-x-auto">
          <button
            type="button"
            onClick={() => {
              navigator.clipboard?.writeText(SNIPPETS[snippetTab]);
              setCopiedSnippet(true);
              setTimeout(() => setCopiedSnippet(false), 1500);
            }}
            className="absolute top-3 right-3 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 flex items-center gap-1.5 text-xs cursor-pointer"
          >
            {copiedSnippet ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
            <span>{copiedSnippet ? "Copied" : "Copy"}</span>
          </button>
          <pre className="whitespace-pre-wrap pr-20">{SNIPPETS[snippetTab]}</pre>
        </div>
      </section>
    </div>
  );
}
