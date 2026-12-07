"use client";

import { Pause, Play } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";

import { useInView } from "./in-view";
import {
  DECLINE_AT,
  EVENTS,
  LATENCY_CEIL,
  LATENCY_FLOOR,
  REVIEW_AT,
  combined,
  verdictOf,
  type StreamEvent,
  type Verdict,
} from "./stream-data";

const ROW_PX = 68;
const VISIBLE = 7;
const TICK_MS = 2200;

/* ---------- media and visibility, as external stores (no setState in effects) ---- */

function subscribeReduced(cb: () => void) {
  const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
  mq.addEventListener("change", cb);
  return () => mq.removeEventListener("change", cb);
}
const getReduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function subscribeVisibility(cb: () => void) {
  document.addEventListener("visibilitychange", cb);
  return () => document.removeEventListener("visibilitychange", cb);
}
const getVisible = () => document.visibilityState === "visible";

/* ---------- pieces --------------------------------------------------------------- */

const VERDICT: Record<Verdict, { label: string; className: string }> = {
  approve: { label: "Approved", className: "bg-approve-soft text-approve" },
  review: { label: "Review", className: "bg-review-soft text-review" },
  decline: { label: "Declined", className: "bg-decline-soft text-decline" },
};

function Badge({ verdict, animate }: { verdict: Verdict; animate: boolean }) {
  const v = VERDICT[verdict];
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-md px-2 text-xs font-medium whitespace-nowrap",
        v.className,
        animate && "lp-stream-badge",
      )}
    >
      {v.label}
    </span>
  );
}

function Chips({ event, animate }: { event: StreamEvent; animate: boolean }) {
  if (event.rules.length === 0) {
    return <span className="text-xs text-white/40">No rules fired, model {event.model.toFixed(2)}</span>;
  }
  return (
    <ul className="flex min-w-0 gap-1.5 overflow-hidden" aria-label="Rules that fired">
      {event.rules.map((r, i) => (
        <li
          key={r.code}
          translate="no"
          style={animate ? { animationDelay: `${140 + i * 70}ms` } : undefined}
          className={cn(
            "shrink-0 rounded-[5px] px-1.5 py-px font-mono text-[11px] leading-[18px] whitespace-nowrap ring-1 ring-inset",
            r.severity === "hard"
              ? "bg-decline-soft text-decline ring-decline/25"
              : "bg-white/[0.04] text-white/80 ring-white/10",
            animate && "lp-stream-chip",
          )}
        >
          {r.code}
          <span className="ml-1.5 text-white/45">{r.severity === "hard" ? "hard" : `+${r.weight!.toFixed(2)}`}</span>
        </li>
      ))}
    </ul>
  );
}

function Row({ event, animate }: { event: StreamEvent; animate: boolean }) {
  return (
    <li
      style={{ height: ROW_PX }}
      className={cn(
        "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 border-b border-white/[0.06] px-4 sm:px-5",
        animate && "lp-stream-row",
      )}
    >
      <div className="min-w-0 space-y-1.5">
        <p className="flex min-w-0 items-baseline gap-2.5">
          <span className="font-medium text-white tabular">{event.amount}</span>
          <span className="truncate text-[13px] text-white/60">{event.merchant}</span>
          <span translate="no" className="font-mono text-[11px] text-white/35 max-sm:hidden">
            {event.customer}
          </span>
        </p>
        <Chips event={event} animate={animate} />
      </div>
      <div className="flex flex-col items-end gap-1">
        <Badge verdict={verdictOf(event)} animate={animate} />
        <span className="text-[11px] text-white/45 tabular">{event.ms.toFixed(1)} ms</span>
      </div>
    </li>
  );
}

/** The latest decision, spelled out: score scale with both thresholds, and the versions. */
function Latest({ event }: { event: StreamEvent }) {
  const score = combined(event);
  const verdict = verdictOf(event);
  const hard = event.rules.find((r) => r.severity === "hard");
  return (
    <div className="lp-stream-detail max-w-[16rem] space-y-5 p-5">
      <div className="space-y-1">
        <p className="text-xs text-white/45">Latest decision</p>
        <p className="flex items-baseline gap-2">
          <span className="text-xl font-semibold tracking-[-0.02em] text-white tabular">{event.amount}</span>
          <Badge verdict={verdict} animate={false} />
        </p>
      </div>
      <div className="space-y-2">
        <div className="flex justify-between text-xs text-white/55">
          <span>Combined score</span>
          <span className="text-white tabular">{hard ? "hard rule" : score.toFixed(2)}</span>
        </div>
        <div className="relative h-1.5 rounded-full bg-white/[0.08]">
          <span
            className={cn(
              "absolute inset-y-0 left-0 w-full origin-left rounded-full transition-transform duration-500 ease-[cubic-bezier(0.23,1,0.32,1)]",
              verdict === "approve" && "bg-chart-approve",
              verdict === "review" && "bg-chart-review",
              verdict === "decline" && "bg-chart-decline",
            )}
            style={{ transform: `scaleX(${hard ? 1 : Math.max(0.02, score)})` }}
          />
          <span className="absolute -top-1 h-3.5 w-px bg-white/50" style={{ left: `${REVIEW_AT * 100}%` }} />
          <span className="absolute -top-1 h-3.5 w-px bg-white/50" style={{ left: `${DECLINE_AT * 100}%` }} />
        </div>
        <div className="relative h-4 text-[11px] text-white/45">
          <span className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: `${REVIEW_AT * 100}%` }}>
            review {REVIEW_AT.toFixed(2)}
          </span>
          <span className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: `${DECLINE_AT * 100}%` }}>
            decline {DECLINE_AT.toFixed(2)}
          </span>
        </div>
      </div>
      <dl className="space-y-1.5 text-xs">
        <div className="flex justify-between gap-4">
          <dt className="text-white/45">Model v1</dt>
          <dd className="text-white/80 tabular">{event.model.toFixed(2)}</dd>
        </div>
        {event.rules.map((r) => (
          <div key={r.code} className="flex justify-between gap-4">
            <dt translate="no" className="font-mono text-white/45">
              {r.code}
            </dt>
            <dd className="text-white/80 tabular">{r.severity === "hard" ? "hard" : `+${r.weight!.toFixed(2)}`}</dd>
          </div>
        ))}
      </dl>
      <p translate="no" className="border-t border-white/[0.08] pt-3 font-mono text-[11px] text-white/40">
        rules@1.0+model@v1+thresholds@1.0
      </p>
    </div>
  );
}

/* ---------- the stream ---------------------------------------------------------- */

/**
 * Synthetic payments arrive at the top, each with the rules that fired, its verdict and a
 * hot-path latency. Deterministic: the same script loops. Server-rendered with its first
 * rows; only ticks after hydration, and only while on screen, in a visible tab, with
 * motion allowed and not paused.
 */
export function DecisionStream({ className }: { className?: string }) {
  const reduced = useSyncExternalStore(subscribeReduced, getReduced, () => true);
  const tabVisible = useSyncExternalStore(subscribeVisibility, getVisible, () => false);
  const [onScreen, setOnScreen] = useState(false);
  const [paused, setPaused] = useState(false);
  const [tick, setTick] = useState(0);

  const rootRef = useRef<HTMLElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  useInView(rootRef, (e) => setOnScreen(e.isIntersecting));

  const running = !reduced && tabVisible && onScreen && !paused;
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setTick((t) => t + 1), TICK_MS);
    return () => window.clearInterval(id);
  }, [running]);

  // Each new row pushes the list down by one row: start one row up and settle into place.
  useLayoutEffect(() => {
    if (tick === 0) return;
    listRef.current?.animate([{ transform: `translateY(-${ROW_PX}px)` }, { transform: "translateY(0)" }], {
      duration: 520,
      easing: "cubic-bezier(0.23, 1, 0.32, 1)",
    });
  }, [tick]);

  const rows = Array.from({ length: VISIBLE + 1 }, (_, i) => {
    const n = tick + VISIBLE - i; // newest first
    return { n, event: EVENTS[n % EVENTS.length] };
  });

  return (
    <figure
      ref={rootRef}
      aria-labelledby="stream-title"
      className={cn("lp-frame overflow-hidden rounded-xl text-white", className)}
    >
      {/* Console chrome, drawn after the real console's header. */}
      <div className="flex h-11 items-center gap-5 border-b border-white/[0.08] px-4 text-[13px] sm:px-5">
        <span aria-hidden className="size-3.5 rounded-[4px] bg-primary" />
        <span className="text-white/45 max-sm:hidden">Overview</span>
        <span className="text-white">Decisions</span>
        <span className="text-white/45 max-sm:hidden">Cases</span>
        <span className="text-white/45 max-md:hidden">Rules &amp; models</span>
      </div>

      <div className="grid lg:grid-cols-[29rem_minmax(0,1fr)]">
        <div className="min-w-0 lg:border-r lg:border-white/[0.08]">
          <div className="flex items-center justify-between gap-3 px-4 pt-4 pb-3 sm:px-5">
            <div>
              <p id="stream-title" className="text-[15px] font-medium text-white">
                Decision stream
              </p>
              <p className="text-xs text-white/50">Synthetic payments, an illustration</p>
            </div>
            {reduced ? null : (
              <button
                type="button"
                onClick={() => {
                  // One control for all hero motion: the stream, the packets and the stack marquee.
                  const next = !paused;
                  setPaused(next);
                  rootRef.current?.closest("section")?.toggleAttribute("data-motion-paused", next);
                }}
                aria-pressed={paused}
                className="pressable inline-flex h-8 items-center gap-2 rounded-full px-3 text-xs text-white/75 ring-1 ring-white/15 transition-[background-color,transform] duration-150 hover:bg-white/[0.06]"
              >
                <span aria-hidden className={cn("size-1.5 rounded-full", running ? "bg-approve" : "bg-white/35")} />
                {paused ? <Play aria-hidden className="size-3" /> : <Pause aria-hidden className="size-3" />}
                {paused ? "Resume" : "Pause"}
                <span className="sr-only"> the decision stream and the motion around it</span>
              </button>
            )}
          </div>
          <div className="flex justify-between border-y border-white/[0.06] px-4 py-1.5 text-[11px] text-white/40 sm:px-5">
            <span>Payment and the rules that fired</span>
            <span>Decision</span>
          </div>
          <div className="relative overflow-hidden" style={{ height: ROW_PX * VISIBLE }}>
            <ul ref={listRef} aria-label="Recent decisions" className="will-change-transform">
              {rows.map(({ n, event }) => (
                <Row key={n} event={event} animate={n > VISIBLE} />
              ))}
            </ul>
            <span
              aria-hidden
              className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-lp-night to-transparent"
            />
          </div>
        </div>
        <div className="max-lg:hidden" aria-live="off">
          <Latest key={rows[0].n} event={rows[0].event} />
        </div>
      </div>

      <figcaption className="border-t border-white/[0.08] px-4 py-3 text-[11px] leading-4 text-white/45 sm:px-5">
        <span className="block max-w-[42rem]">
          Illustration on synthetic data, scored with the released rules and thresholds. Latencies sit in the measured
          hot-path range, p50 {LATENCY_FLOOR} ms to p99 {LATENCY_CEIL} ms.
        </span>
      </figcaption>
    </figure>
  );
}
