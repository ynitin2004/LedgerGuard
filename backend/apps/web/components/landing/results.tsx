import { PercentileStrip } from "@/components/percentile-strip";
import { FACTS, LATENCY, type Source } from "@/lib/landing-facts";

import { Container } from "./parts";

/** The facts the band shows, in this order (all of them are in lib/landing-facts.ts). */
const SHOWN_FACTS = ["replay", "chaos", "recall", "llm"];

function Cite({ source }: { source: Source }) {
  return (
    <p className="text-xs leading-5 text-muted-foreground">
      Source: <span className="font-mono text-foreground/75">{source.doc}</span>, {source.section}
    </p>
  );
}

/** "Measured, not estimated": the dark band. Latency is always p50 / p93 / p97 / p99. */
export function Results() {
  const facts = SHOWN_FACTS.map((id) => FACTS.find((f) => f.id === id)).filter((f) => f !== undefined);
  return (
    <section id="results" aria-labelledby="results-title" className="lp-dark scroll-mt-16 py-20 sm:py-28">
      <Container>
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] lg:items-end">
          <h2
            id="results-title"
            className="text-[2rem] leading-[1.08] font-semibold tracking-[-0.035em] text-balance text-white sm:text-[2.75rem]"
          >
            Measured, not estimated.
          </h2>
          <p className="text-[0.9375rem] leading-6 text-pretty text-muted-foreground">
            Every figure comes from a recorded run in the repository. Synthetic data, every service on one machine
            (Intel i7-14700, Docker on WSL2). Latency is reported as p50, p93, p97 and p99.
          </p>
        </div>

        <div className="mt-14 divide-y divide-white/10 border-y border-white/10">
          {LATENCY.map((f) => (
            <div key={f.id} className="grid gap-6 py-8 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:gap-16">
              <div className="space-y-2">
                <h3 className="text-lg font-medium tracking-[-0.01em] text-white">{f.label}</h3>
                <p className="text-sm leading-[1.4rem] text-pretty text-muted-foreground">{f.context}</p>
              </div>
              <div className="space-y-3">
                <PercentileStrip
                  size="lg"
                  values={{ p50: f.p50, p93: f.p93, p97: f.p97, p99: f.p99 }}
                  target={f.target ? { ms: f.target.p99, label: f.target.label } : undefined}
                />
                {f.note ? <p className="text-sm text-muted-foreground">{f.note}</p> : null}
                <Cite source={f.source} />
              </div>
            </div>
          ))}
        </div>

        <dl className="mt-14 grid gap-px overflow-hidden rounded-2xl bg-white/10 sm:grid-cols-2 lg:grid-cols-4">
          {facts.map((f) => (
            <div key={f.id} className="flex flex-col gap-3 bg-lp-night p-6">
              <dt className="space-y-1">
                <span className="block text-[2rem] leading-10 font-semibold tracking-[-0.03em] text-white tabular">
                  {f.value}
                </span>
                <span className="block text-[0.9375rem] font-medium text-white/85">{f.label}</span>
              </dt>
              <dd className="flex flex-1 flex-col justify-between gap-4">
                <p className="text-sm leading-[1.4rem] text-pretty text-muted-foreground">{f.detail}</p>
                <Cite source={f.source} />
              </dd>
            </div>
          ))}
        </dl>
      </Container>
    </section>
  );
}
