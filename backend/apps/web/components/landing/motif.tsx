import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * The landing page's one visual motif: the score rule. A 0-1 line with two ticks, the review
 * threshold (0.125) and the decline threshold (0.80) of thresholds 1.1, which split it into the
 * three verdicts. Every illustration on the page is drawn on this rule, in the same strokes:
 * 1.5px ink lines, verdict-coloured dots, the AI's dashed lilac.
 */

export const INK = "#0c1a1d";
export const VERDICT = { approve: "#17783f", review: "#b07614", decline: "#c8323a" } as const;
export const VERDICT_TINT = { approve: "#e3f1e8", review: "#f7ecd6", decline: "#f8e1e1" } as const;
export const LILAC = "#5b4bc4";

type Verdict = keyof typeof VERDICT;

const REVIEW = 0.125;
const DECLINE = 0.8;

export function verdictOf(score: number): Verdict {
  if (score >= DECLINE) return "decline";
  if (score >= REVIEW) return "review";
  return "approve";
}

/* ---------- the large rule (decision-scale section) -------------------------------------- */

const DOTS = [0.04, 0.07, 0.09, 0.11, 0.21, 0.38, 0.55, 0.86, 0.93];

/**
 * The rule at full width: three zones, the two thresholds labelled, a handful of payments
 * as dots where their combined score fell. Illustration only; the dots are not data.
 */
export function ScoreRuleLarge({ className }: { className?: string }) {
  const W = 1000;
  const x = (v: number) => 8 + v * (W - 16);
  return (
    <svg viewBox={`0 0 ${W} 150`} className={cn("block h-auto w-full overflow-visible", className)} aria-hidden>
      {/* zones */}
      <rect x={x(0)} y={64} width={x(REVIEW) - x(0)} height={22} fill={VERDICT_TINT.approve} />
      <rect x={x(REVIEW)} y={64} width={x(DECLINE) - x(REVIEW)} height={22} fill={VERDICT_TINT.review} />
      <rect x={x(DECLINE)} y={64} width={x(1) - x(DECLINE)} height={22} fill={VERDICT_TINT.decline} />
      {/* rule */}
      <line x1={x(0)} x2={x(1)} y1={86} y2={86} stroke={INK} strokeWidth={1.5} />
      {[0, 1].map((v) => (
        <line key={v} x1={x(v)} x2={x(v)} y1={80} y2={92} stroke={INK} strokeWidth={1.5} />
      ))}
      {[REVIEW, DECLINE].map((v) => (
        <line key={v} x1={x(v)} x2={x(v)} y1={40} y2={100} stroke={INK} strokeWidth={1.5} />
      ))}
      {/* payments */}
      {DOTS.map((d) => (
        <circle
          key={d}
          cx={x(d)}
          cy={75}
          r={6}
          fill={VERDICT[verdictOf(d)]}
        />
      ))}
      {/* labels */}
      <g fontFamily="var(--font-plex-mono), ui-monospace, monospace" fontSize={15} fill={INK}>
        <text x={x(0)} y={120}>0</text>
        <text x={x(1)} y={120} textAnchor="end">1</text>
        <text x={x(REVIEW) + 8} y={34}>review 0.125</text>
        <text x={x(DECLINE) + 8} y={34}>decline 0.80</text>
      </g>
    </svg>
  );
}

/* ---------- small glyphs, one per product area ------------------------------------------ */

const GW = 240;
const GY = 92;
const gx = (v: number) => 20 + v * 200;

/** The shared base of every glyph: the rule, its ends and the two threshold ticks. */
function Base({ y = GY, dashed = false }: { y?: number; dashed?: boolean }) {
  return (
    <g stroke={INK} strokeWidth={1.5} fill="none">
      <line x1={gx(0)} x2={gx(1)} y1={y} y2={y} strokeDasharray={dashed ? "4 4" : undefined} />
      <line x1={gx(0)} x2={gx(0)} y1={y - 5} y2={y + 5} />
      <line x1={gx(1)} x2={gx(1)} y1={y - 5} y2={y + 5} />
      <line x1={gx(REVIEW)} x2={gx(REVIEW)} y1={y - 9} y2={y + 9} />
      <line x1={gx(DECLINE)} x2={gx(DECLINE)} y1={y - 9} y2={y + 9} />
    </g>
  );
}

function Dot({ v, y = GY - 9, hollow = false }: { v: number; y?: number; hollow?: boolean }) {
  const c = VERDICT[verdictOf(v)];
  return <circle cx={gx(v)} cy={y} r={5} fill={hollow ? "#fff" : c} stroke={c} strokeWidth={1.5} />;
}

function Glyph({ children }: { children: ReactNode }) {
  return (
    <svg viewBox={`0 0 ${GW} 120`} className="block h-auto w-full max-w-[15rem]" aria-hidden>
      {children}
    </svg>
  );
}

/** Real-time decisions: three payments drop onto the rule and land in three verdicts. */
export function GlyphDecisions() {
  return (
    <Glyph>
      <Base />
      {[0.06, 0.46, 0.91].map((v, i) => (
        <g key={v}>
          <line x1={gx(v)} x2={gx(v)} y1={22 + i * 6} y2={GY - 18} stroke={INK} strokeWidth={1.5} strokeDasharray="2 4" />
          <Dot v={v} />
        </g>
      ))}
    </Glyph>
  );
}

/** Explainable rules + ML: the model score plus soft-rule weights, laid end to end. */
export function GlyphExplain() {
  const parts = [
    { from: 0, to: 0.46, y: 30 },
    { from: 0.46, to: 0.66, y: 46 },
    { from: 0.66, to: 0.86, y: 62 },
  ];
  return (
    <Glyph>
      <Base />
      {parts.map((p) => (
        <g key={p.y}>
          <rect x={gx(p.from)} y={p.y} width={gx(p.to) - gx(p.from)} height={8} rx={2} fill={p.from === 0 ? INK : VERDICT.review} />
          <line x1={gx(p.to)} x2={gx(p.to)} y1={p.y + 8} y2={p.y + 14} stroke={INK} strokeWidth={1} />
        </g>
      ))}
      <line x1={gx(0.86)} x2={gx(0.86)} y1={70} y2={GY - 14} stroke={INK} strokeWidth={1.5} strokeDasharray="2 3" />
      <Dot v={0.86} />
    </Glyph>
  );
}

/** AI investigation: a dashed lilac note above a decline, citing it; it touches nothing. */
export function GlyphInvestigate() {
  return (
    <Glyph>
      <Base />
      <Dot v={0.9} />
      <rect x={gx(0.22)} y={14} width={gx(0.74) - gx(0.22)} height={40} rx={6} fill="#f2f0ff" stroke={LILAC} strokeWidth={1.5} strokeDasharray="4 3" />
      <line x1={gx(0.28)} x2={gx(0.62)} y1={28} y2={28} stroke={LILAC} strokeWidth={2} strokeLinecap="round" />
      <line x1={gx(0.28)} x2={gx(0.52)} y1={40} y2={40} stroke={LILAC} strokeWidth={2} strokeLinecap="round" />
      <path d={`M ${gx(0.74)} 34 C ${gx(0.86)} 34, ${gx(0.9)} 46, ${gx(0.9)} ${GY - 18}`} stroke={LILAC} strokeWidth={1.5} strokeDasharray="3 3" fill="none" />
    </Glyph>
  );
}

/** Case management: the analyst moves a held payment; the engine's verdict stays on record. */
export function GlyphCases() {
  return (
    <Glyph>
      <Base />
      <Dot v={0.88} hollow />
      <Dot v={0.06} />
      <path d={`M ${gx(0.86)} ${GY - 18} C ${gx(0.7)} 18, ${gx(0.2)} 18, ${gx(0.08)} ${GY - 20}`} stroke={INK} strokeWidth={1.5} fill="none" />
      <path d={`M ${gx(0.08) - 5} ${GY - 27} L ${gx(0.08)} ${GY - 19} L ${gx(0.08) + 6} ${GY - 26}`} stroke={INK} strokeWidth={1.5} fill="none" />
      <circle cx={gx(0.47)} cy={33} r={9} fill="#fff" stroke={INK} strokeWidth={1.5} />
      <circle cx={gx(0.47)} cy={31} r={3} fill={INK} />
    </Glyph>
  );
}

/** Model governance: the active model and the shadow scoring the same payments. */
export function GlyphModels() {
  const pairs = [
    [0.08, 0.05],
    [0.42, 0.61],
    [0.83, 0.92],
  ];
  return (
    <Glyph>
      <Base y={46} />
      <Base y={GY + 6} dashed />
      {pairs.map(([a, s]) => (
        <g key={a}>
          <Dot v={a} y={37} />
          <Dot v={s} y={GY - 3} hollow />
        </g>
      ))}
    </Glyph>
  );
}

/** Reliability and replay: the same snapshot decided again lands on the same spot. */
export function GlyphReplay() {
  const vs = [0.05, 0.33, 0.9];
  return (
    <Glyph>
      <Base y={46} />
      <Base y={GY + 6} />
      {vs.map((v) => (
        <g key={v}>
          <Dot v={v} y={37} />
          <line x1={gx(v)} x2={gx(v)} y1={52} y2={GY - 9} stroke={INK} strokeWidth={1.5} strokeDasharray="2 3" />
          <Dot v={v} y={GY - 3} />
        </g>
      ))}
    </Glyph>
  );
}
