import { cn } from "@/lib/utils";

import { InView } from "./in-view";

/**
 * "One atomic write", drawn isometrically: the four rows a decision writes drop into place
 * as a stack, the transaction boundary closes around them, and an event leaves the outbox
 * for Redpanda. Scroll-driven (animation-timeline: view()) where supported, with an
 * IntersectionObserver fallback; the server renders the final state, so it reads fully
 * without JS and under reduced motion.
 *
 * Geometry: 2:1 isometric slabs, 280 x 140 top face, 30 thick, stacked 38 apart.
 */

const SLABS: { table: string; note: string; outbox?: boolean }[] = [
  { table: "outbox_events", note: "to publish", outbox: true },
  { table: "audit_events", note: "append-only" },
  { table: "risk_decisions", note: "verdict, versions" },
  { table: "transactions", note: "amount_minor" },
];

const OX = 60; // stack left
const TOP = 100; // top slab's y
const STEP = 38; // slab pitch (30 thick + 8 gap)

/** One slab: 280 x 140 top face, 30 thick. Table name on the left face, a note on the right. */
function Slab({ table, note, outbox }: { table: string; note: string; outbox?: boolean }) {
  return (
    <svg viewBox="0 0 280 170" width="280" height="170" fill="none" className="block overflow-visible">
      <path d="M0 70L140 140V170L0 100Z" fill={outbox ? "#d5ecef" : "#ffffff"} />
      <path d="M140 140L280 70V100L140 170Z" fill={outbox ? "#a9d3d9" : "#d3dee2"} />
      <path d="M0 70L140 0L280 70L140 140Z" fill={outbox ? "#ecf7f8" : "#f6f9fa"} />
      <path
        d="M0 70L140 0L280 70L140 140ZM0 70V100L140 170L280 100V70M140 140V170"
        stroke="#0d191f"
        strokeOpacity="0.18"
        strokeLinejoin="round"
      />
      <g transform="translate(14 77) matrix(1 0.5 0 1 0 0)">
        <text y="13" className="fill-lp-ink font-mono" fontSize="12.5" fontWeight="500">
          {table}
        </text>
      </g>
      <g transform="translate(154 133) matrix(1 -0.5 0 1 0 0)">
        <text y="13" className={outbox ? "fill-[#075c66]" : "fill-lp-quiet"} fontSize="11">
          {note}
        </text>
      </g>
      {outbox ? (
        <g transform="translate(140 70) matrix(1 0.5 -1 0.5 0 0)">
          <text y="34" textAnchor="middle" className="fill-[#075c66] font-mono" fontSize="11">
            transaction.evaluated
          </text>
        </g>
      ) : null}
    </svg>
  );
}

export function AtomicWrite({ className }: { className?: string }) {
  return (
    <figure className={cn("lp-atomic relative", className)}>
      <figcaption className="sr-only">
        The four rows one payment writes, transactions, risk_decisions, audit_events and outbox_events, stacked inside
        one Postgres transaction. After the commit, the outbox event is published to Redpanda.
      </figcaption>
      <InView aria-hidden className="lp-atomic-stage relative h-[450px] w-[470px]" rootMargin="0px 0px -10% 0px">
        {/* The transaction boundary closes once every row is in. */}
        <svg viewBox="0 0 470 450" width="470" height="450" fill="none" className="lp-atomic-frame absolute inset-0">
          <path
            d={`M${OX + 140} 86L${OX + 294} 163V321L${OX + 140} 398L${OX - 14} 321V163Z`}
            stroke="#0b7a88"
            strokeWidth="1.25"
            strokeDasharray="5 5"
            strokeLinejoin="round"
          />
        </svg>
        <p className="lp-atomic-frame absolute top-[412px] left-[60px] w-[280px] text-center">
          <span className="rounded-full bg-lp-paper px-3 py-1 text-xs font-medium text-lp-ink ring-1 ring-lp-rule">
            One Postgres transaction: all four, or none
          </span>
        </p>

        {SLABS.map((s, k) => (
          <div
            key={s.table}
            data-d={SLABS.length - 1 - k}
            className="lp-slab absolute"
            style={{ left: OX, top: TOP + k * STEP, zIndex: SLABS.length - k }}
          >
            <Slab {...s} />
          </div>
        ))}

        {/* The event leaves the outbox for the topic. */}
        <svg
          viewBox="0 0 470 450"
          width="470"
          height="450"
          fill="none"
          className="lp-atomic-line absolute inset-0 z-10"
        >
          <path d={`M${OX + 140} 170L${OX + 330} 75`} stroke="#0b7a88" strokeWidth="1.25" strokeDasharray="2 4" />
        </svg>
        <p className="lp-atomic-line absolute top-[44px] left-[352px] z-10">
          <span className="rounded-full bg-lp-night px-2.5 py-1 font-mono text-[11px] text-white">Redpanda</span>
        </p>
        <div className="lp-atomic-packet absolute z-20" style={{ left: OX + 140 - 14, top: 170 - 26 }}>
          <svg viewBox="0 0 28 26" width="28" height="26" fill="none">
            <path d="M0 7L14 14V26L0 19Z" fill="#0b7a88" />
            <path d="M14 14L28 7V19L14 26Z" fill="#075c66" />
            <path d="M0 7L14 0L28 7L14 14Z" fill="#3cc4d6" />
          </svg>
        </div>
      </InView>
    </figure>
  );
}
