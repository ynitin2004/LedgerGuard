import { FACTS, LATENCY, type LatencyFact } from "@/lib/landing-facts";
import { cn } from "@/lib/utils";

import { INK, VERDICT } from "./motif";
import { Cite, Container, SectionHeading } from "./parts";

const KEYS = ["p50", "p93", "p97", "p99"] as const;

function ms(v: number): string {
  return v >= 100 ? v.toFixed(0) : v.toFixed(1);
}

/** The four percentiles on one 0..max scale, with the plan's p99 target as a dashed line. */
function Scale({ f }: { f: LatencyFact }) {
  const top = Math.max(f.p99, f.target?.p99 ?? 0) * 1.04;
  const pos = (v: number) => `${(v / top) * 100}%`;
  const over = f.target ? f.p99 > f.target.p99 : false;
  return (
    <div aria-hidden className="relative h-9">
      <span className="absolute top-4 right-0 left-0 h-px bg-lp-rule" />
      <span
        className="absolute top-[13px] left-0 h-[7px] rounded-full"
        style={{ width: pos(f.p99), background: over ? VERDICT_SOFT.over : VERDICT_SOFT.ok }}
      />
      {KEYS.map((k) => (
        <span key={k} className="absolute top-2.5 h-[13px] w-[2px] -translate-x-1/2 rounded-full" style={{ left: pos(f[k]), background: INK }} />
      ))}
      {f.target ? (
        <span className="absolute top-0 bottom-0 border-l border-dashed" style={{ left: pos(f.target.p99), borderColor: VERDICT.decline }}>
          <span
            className={cn(
              "absolute top-[22px] font-mono text-[0.6875rem] whitespace-nowrap text-lp-quiet",
              f.target.p99 / top > 0.6 ? "right-1.5" : "left-1.5",
            )}
          >
            {f.target.p99} ms target
          </span>
        </span>
      ) : null}
    </div>
  );
}

const VERDICT_SOFT = { ok: "#cfe3dd", over: "#f1cfcf" };

/** "Measured, not estimated". Latency is always p50 / p93 / p97 / p99, each with its source. */
export function Results() {
  return (
    <section id="results" aria-labelledby="results-title" className="scroll-mt-20 border-t border-lp-rule py-20 sm:py-28">
      <Container>
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] lg:items-end">
          <SectionHeading id="results-title" title="Measured, not estimated" />
          <p className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">
            Every figure comes from a recorded run in the repository, on synthetic data with every service on one
            laptop. Latency is always reported as p50, p93, p97 and p99.
          </p>
        </div>

        <div className="mt-12 divide-y divide-lp-rule border-y border-lp-rule">
          {LATENCY.map((f) => (
            <div key={f.id} className="grid gap-5 py-8 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)] lg:gap-14">
              <div className="space-y-2">
                <h3 className="text-lg font-medium tracking-[-0.01em]">{f.label}</h3>
                <p className="text-sm leading-[1.4rem] text-pretty text-lp-quiet">{f.context}</p>
                {f.verdict ? <p className="text-sm font-medium">{f.verdict}</p> : null}
              </div>
              <div className="min-w-0 space-y-3">
                <dl className="grid grid-cols-4 gap-x-3">
                  {KEYS.map((k) => {
                    const over = f.target !== undefined && f[k] > f.target.p99;
                    return (
                      <div key={k} className="min-w-0">
                        <dt className="font-mono text-xs text-lp-quiet">{k}</dt>
                        <dd className={cn("font-mono text-[1.0625rem] font-medium tabular-nums sm:text-[1.5rem]", over && "text-[#b42a33]")}>
                          {ms(f[k])}
                          <span className="ml-1 text-xs font-normal text-lp-quiet">ms</span>
                        </dd>
                      </div>
                    );
                  })}
                </dl>
                <Scale f={f} />
                <Cite source={f.source} />
              </div>
            </div>
          ))}
        </div>

        <dl className="mt-14 grid gap-x-10 sm:grid-cols-2 lg:grid-cols-4">
          {FACTS.map((f) => (
            <div key={f.id} className="flex flex-col gap-3 border-t-2 border-lp-ink pt-5 pb-8">
              <dt className="space-y-1">
                <span className="block text-[2rem] leading-10 font-semibold tracking-[-0.03em] tabular-nums">{f.value}</span>
                <span className="block text-[0.9375rem] font-medium">{f.label}</span>
              </dt>
              <dd className="flex flex-1 flex-col justify-between gap-4">
                <p className="text-sm leading-[1.4rem] text-pretty text-lp-quiet">{f.detail}</p>
                <Cite source={f.source} />
              </dd>
            </div>
          ))}
        </dl>
      </Container>
    </section>
  );
}
