import {
  BookOpen,
  Check,
  Copy,
  FlaskConical,
  Play,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useState } from "react";
import type { ActiveView } from "../types";

interface HeaderBannerProps {
  activeView: ActiveView;
  onSelectView: (view: ActiveView) => void;
  onComparePolicies: () => void;
  onOpenFlagshipCase: () => void;
  onResetDemo: () => void;
  onCopyShareLink: () => Promise<boolean>;
  busy: boolean;
}

const TABS: Array<{ id: ActiveView; label: string; Icon: typeof ShieldCheck }> = [
  { id: "policy_lab", label: "Policy Lab", Icon: FlaskConical },
  { id: "review", label: "$75,000 Case Review", Icon: ShieldAlert },
  { id: "how_it_works", label: "How I Built This", Icon: BookOpen },
  { id: "advanced", label: "Advanced Tools", Icon: Wrench },
];

export function HeaderBanner({
  activeView,
  onSelectView,
  onComparePolicies,
  onOpenFlagshipCase,
  onResetDemo,
  onCopyShareLink,
  busy,
}: HeaderBannerProps) {
  const [copiedLink, setCopiedLink] = useState(false);

  const handleCopy = async () => {
    const ok = await onCopyShareLink();
    if (ok) {
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 2200);
    }
  };

  return (
    <header className="bg-white border-b border-slate-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-8 pt-6 pb-4 space-y-5">
        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
          <div className="space-y-2 max-w-2xl">
            <div className="flex flex-wrap items-center gap-2">
              <div className="h-8 w-8 rounded-lg bg-slate-900 text-white flex items-center justify-center">
                <ShieldCheck className="w-4 h-4" />
              </div>
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                VeriFlow · Payment Control Lab
              </span>
              <span className="inline-flex items-center rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                Synthetic data · No money moves
              </span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              Test payment controls before they touch real money.
            </h1>
            <p className="text-[15px] sm:text-base text-slate-600">
              Replay 1,000 simulated supplier payments against two policies. See what changes before you turn a rule on.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={onComparePolicies}
              disabled={busy}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 disabled:opacity-60 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
            >
              <Play className="w-4 h-4 fill-current" />
              <span>Compare payment policies</span>
            </button>

            <button
              type="button"
              onClick={onOpenFlagshipCase}
              disabled={busy}
              className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl border border-slate-300 bg-white text-slate-800 text-sm font-semibold hover:bg-slate-50 disabled:opacity-60 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
            >
              <ShieldAlert className="w-4 h-4 text-slate-600" />
              <span>Open the $75,000 case</span>
            </button>

            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-slate-700 text-xs font-medium hover:bg-slate-50 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
            >
              {copiedLink ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-600" />
                  <span>Link copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-slate-500" />
                  <span>Share fresh link</span>
                </>
              )}
            </button>

            <button
              type="button"
              onClick={onResetDemo}
              disabled={busy}
              className="inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-slate-700 text-xs font-medium hover:bg-slate-50 disabled:opacity-60 transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
            >
              <RotateCcw className="w-3.5 h-3.5 text-slate-500" />
              <span>Reset demo</span>
            </button>
          </div>
        </div>

        <nav className="flex flex-wrap gap-2 pt-1" aria-label="Main Views">
          {TABS.map(({ id, label, Icon }) => {
            const active = activeView === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => onSelectView(id)}
                className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 ${
                  active
                    ? "bg-slate-900 text-white"
                    : id === "advanced"
                    ? "bg-white border border-slate-200 text-slate-600 hover:bg-slate-50"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200/80"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{label}</span>
              </button>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
