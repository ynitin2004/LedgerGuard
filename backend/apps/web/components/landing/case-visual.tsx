import { Sparkles } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";

import { cn } from "@/lib/utils";

import { InView } from "./in-view";
import { DECLINE_AT, EVENTS, REVIEW_AT, combined } from "./stream-data";

/**
 * One flagged payment, as the case story builds it. The same synthetic payment the hero
 * stream declines (Orbit Jewelers, 0.46 + 0.20 + 0.20 = 0.86), so the numbers agree.
 * Parts carry data-from={step}; .lp-story[data-step] in landing.css hides later parts.
 */
const CASE = EVENTS.find((e) => e.merchant === "Orbit Jewelers")!;
const SCORE = combined(CASE);

const DETAIL: Record<string, string> = {
  AMOUNT_ZSCORE: "Far above this customer’s usual amounts",
  VELOCITY_1H: "Ninth payment from this customer in an hour",
};

/**
 * A part that arrives at step `from`. Until then a faint dashed slot holds its place. With
 * `only` set (phones), only that step's part renders, with no slot.
 */
function Part({
  from,
  only,
  className,
  children,
}: {
  from: number;
  only?: number;
  className?: string;
  children: ReactNode;
}) {
  if (only !== undefined) return only === from ? <div className={className}>{children}</div> : null;
  return (
    <div data-from={from} className="relative">
      <span aria-hidden className="lp-slot absolute inset-0 rounded-lg border border-dashed border-lp-ghost/40" />
      <div className={cn("lp-part", className)}>{children}</div>
    </div>
  );
}

function Signal({
  i,
  code,
  kind,
  weight,
  detail,
}: {
  i: number;
  code: string;
  kind: string;
  weight: string;
  detail: string;
}) {
  return (
    <li
      className="lp-sig grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 rounded-lg bg-lp-paper px-3.5 py-2.5 ring-1 ring-lp-rule"
      style={{ "--i": i } as CSSProperties}
    >
      <div className="min-w-0">
        <p translate="no" className="truncate font-mono text-[0.8125rem] font-medium text-lp-ink">
          {code}
        </p>
        <p className="truncate text-xs text-lp-quiet">{detail}</p>
      </div>
      <div className="flex items-center gap-2">
        <span className="rounded-md bg-[#f8efdc] px-1.5 py-0.5 text-[11px] font-medium text-[#7a5200]">{kind}</span>
        <span className="w-10 text-right text-sm font-medium text-lp-ink tabular">{weight}</span>
      </div>
    </li>
  );
}

/** The whole case (desktop, pinned), or with `only` one step's part of it (phones). */
export function CaseVisual({ className, only }: { className?: string; only?: number }) {
  return (
    <div className={cn("rounded-[1.25rem] bg-[#e2eff0] p-3 sm:p-5", className)}>
      <InView
        rootMargin="0px 0px -15% 0px"
        className="space-y-3 rounded-xl bg-lp-canvas p-4 shadow-[0_1px_0_rgb(13_25_31/0.04),0_20px_40px_-28px_rgb(13_25_31/0.35)] ring-1 ring-lp-rule sm:p-5"
      >
        {/* The payment */}
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p className="flex items-baseline gap-2.5">
            <span className="text-[1.625rem] leading-8 font-semibold tracking-[-0.03em] tabular">{CASE.amount}</span>
            <span className="text-sm text-lp-quiet">{CASE.merchant}</span>
          </p>
          <span translate="no" className="font-mono text-xs text-lp-quiet">
            {CASE.customer}
          </span>
        </div>

        {/* Step 1: signals stack in, the combined score fills to the threshold. */}
        {only === undefined || only === 0 ? (
          <>
            <ul className="space-y-1.5" aria-label="Signals">
              <Signal
                i={0}
                code="model v1"
                kind="model"
                weight={CASE.model.toFixed(2)}
                detail="Logistic model on 8 features"
              />
              {CASE.rules.map((r, i) => (
                <Signal
                  key={r.code}
                  i={i + 1}
                  code={r.code}
                  kind={r.severity}
                  weight={`+${r.weight!.toFixed(2)}`}
                  detail={DETAIL[r.code] ?? ""}
                />
              ))}
            </ul>
            <div className="space-y-1.5 pt-1">
              <div className="flex justify-between text-xs">
                <span className="text-lp-quiet">Combined score</span>
                <span className="font-medium tabular">{SCORE.toFixed(2)}</span>
              </div>
              <div className="relative h-2 rounded-full bg-lp-mat">
                <span
                  className="lp-fill absolute inset-y-0 left-0 w-full origin-left rounded-full bg-[#e0484e]"
                  style={{ transform: `scaleX(${SCORE})` }}
                />
                <span className="absolute -top-1 h-4 w-px bg-lp-ink/50" style={{ left: `${REVIEW_AT * 100}%` }} />
                <span className="absolute -top-1 h-4 w-px bg-lp-ink/50" style={{ left: `${DECLINE_AT * 100}%` }} />
              </div>
              <div className="relative h-4 text-[11px] text-lp-quiet">
                <span className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: `${REVIEW_AT * 100}%` }}>
                  review {REVIEW_AT.toFixed(2)}
                </span>
                <span className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: `${DECLINE_AT * 100}%` }}>
                  decline {DECLINE_AT.toFixed(2)}
                </span>
              </div>
            </div>
          </>
        ) : null}

        {/* Step 2: the verdict, with its reasons and versions. */}
        <Part from={1} only={only} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-lp-rule pt-3">
          <span className="rounded-md bg-[#fde4e4] px-2 py-0.5 text-sm font-medium text-[#a51d25]">Declined</span>
          <span className="text-sm text-lp-body">{SCORE.toFixed(2)} is past the decline threshold</span>
          <span translate="no" className="w-full font-mono text-[11px] text-lp-quiet">
            rules@1.0+model@v1+thresholds@1.0
          </span>
        </Part>

        {/* Step 3: the advisory summary, every claim cited. */}
        <Part from={2} only={only} className="rounded-lg border border-dashed border-[#b9aef0] bg-[#f1eefe] p-3.5">
          <p className="flex items-center gap-2 text-xs font-medium text-[#4f40b5]">
            <Sparkles aria-hidden className="size-3.5" />
            AI summary, advisory only
            <span className="ml-auto font-normal text-[#5f54a6]">Confidence: medium</span>
          </p>
          <p className="mt-2 text-sm leading-[1.35rem] text-pretty text-lp-ink">
            Declined because the amount is far above this customer’s usual
            <sup className="ml-0.5 font-mono text-[10px] text-[#4f40b5]">[1]</sup> and it is the ninth payment within an
            hour<sup className="ml-0.5 font-mono text-[10px] text-[#4f40b5]">[2]</sup>. Suggested: contact the customer
            before any override.
          </p>
          <p className="mt-2 font-mono text-[11px] text-[#5f54a6]">[1] AMOUNT_ZSCORE [2] VELOCITY_1H</p>
        </Part>

        {/* Step 4: the analyst decides; the override is a new row. */}
        <Part from={3} only={only} className="space-y-1.5">
          <div className="flex items-center justify-between gap-3 rounded-lg bg-lp-paper px-3.5 py-2 text-sm ring-1 ring-lp-rule">
            <span className="text-lp-quiet">Engine</span>
            <span className="font-medium">Decline, 0.86</span>
          </div>
          <div className="flex items-center justify-between gap-3 rounded-lg bg-lp-ink px-3.5 py-2 text-sm text-white">
            <span className="text-white/65">Analyst override, new row</span>
            <span className="font-medium">Approve</span>
          </div>
        </Part>
      </InView>
    </div>
  );
}
