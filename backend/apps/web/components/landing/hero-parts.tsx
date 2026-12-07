import type { CSSProperties } from "react";

import { cn } from "@/lib/utils";

import { InView } from "./in-view";

/* ---------- headline ------------------------------------------------------------ */

/**
 * The headline arrives word by word: each word sharpens from a blur, and the words that end
 * in ink first land grey and then darken. Pure CSS (works without JS); the darkening is an
 * ink copy fading in over a grey copy, so only opacity and filter animate. The grey copy is
 * aria-hidden, so the heading's accessible name is the sentence once.
 */
const WORDS: { text: string; ink: boolean }[] = [
  { text: "Every", ink: false },
  { text: "payment,", ink: false },
  { text: "decided", ink: true },
  { text: "and", ink: true },
  { text: "explained.", ink: true },
];

export function HeroHeadline({ id, className }: { id: string; className?: string }) {
  return (
    <h1 id={id} className={className}>
      {WORDS.map((w, i) => (
        <span key={w.text}>
          {i > 0 ? " " : null}
          <span className="lp-word" style={{ "--i": i } as CSSProperties}>
            {w.ink ? (
              <>
                <span aria-hidden className="lp-word-ghost">
                  {w.text}
                </span>
                <span className="lp-word-ink">{w.text}</span>
              </>
            ) : (
              <span className="text-lp-ghost">{w.text}</span>
            )}
          </span>
        </span>
      ))}
    </h1>
  );
}

/* ---------- tracks with packets ------------------------------------------------- */

/** The three ruled tracks, in the SVG's own pixel units (it is drawn at 1:1). */
const TRACKS = [
  "M0 20H300c14 0 20 6 26 14l10 14c6 8 12 12 26 12H760",
  "M0 76H170c14 0 20 6 26 14l6 8c6 8 12 12 26 12H760",
  "M0 118H760",
];

/**
 * Packets ride the tracks in the colour of their verdict. CSS offset-path; paused while
 * off-screen (data-inview) and shown parked at fixed points under reduced motion.
 */
const PACKETS: { track: number; tone: string; dur: number; delay: number; at: number; wide?: boolean }[] = [
  { track: 0, tone: "#1f9d61", dur: 7.5, delay: -1.2, at: 15, wide: true },
  { track: 0, tone: "#1f9d61", dur: 7.5, delay: -5, at: 62, wide: true },
  { track: 1, tone: "#d99a1e", dur: 9, delay: -3.4, at: 58 },
  { track: 2, tone: "#e0484e", dur: 11, delay: -7.6, at: 74 },
  { track: 2, tone: "#0b7a88", dur: 11, delay: -2, at: 40 },
];

export function Tracks({ className }: { className?: string }) {
  return (
    <InView aria-hidden className={cn("lp-tracks h-[130px] w-[760px]", className ?? "relative")}>
      <svg viewBox="0 0 760 130" width="760" height="130" fill="none" className="absolute inset-0">
        <g stroke="#c9d4d8" strokeWidth="1">
          {TRACKS.map((d) => (
            <path key={d} d={d} />
          ))}
        </g>
      </svg>
      {PACKETS.map((p, i) => (
        <span
          key={i}
          className={cn("lp-packet", p.wide && "lp-packet-wide")}
          style={
            {
              offsetPath: `path("${TRACKS[p.track]}")`,
              "--at": `${p.at}%`,
              "--dur": `${p.dur}s`,
              "--delay": `${p.delay}s`,
              background: p.tone,
            } as CSSProperties
          }
        />
      ))}
    </InView>
  );
}

/* ---------- built-on marquee ---------------------------------------------------- */

/** A slow, seamless loop of the real stack. Pauses on hover and off-screen; static under reduced motion. */
export function StackMarquee({ items }: { items: string[] }) {
  const list = (hidden: boolean) => (
    <ul
      aria-hidden={hidden || undefined}
      className={cn("lp-marquee-list flex shrink-0 items-center gap-14 pr-14", hidden && "lp-marquee-dup")}
    >
      {items.map((s) => (
        <li
          key={s}
          translate="no"
          className="text-[1.0625rem] font-semibold tracking-[-0.02em] whitespace-nowrap text-lp-ghost"
        >
          {s}
        </li>
      ))}
    </ul>
  );
  return (
    <InView className="lp-marquee min-w-0 flex-1">
      <div className="lp-marquee-track flex w-max">
        {list(false)}
        {list(true)}
      </div>
    </InView>
  );
}
