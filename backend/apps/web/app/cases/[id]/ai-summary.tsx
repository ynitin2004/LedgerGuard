import type { ReactNode } from "react";
import { Sparkles } from "lucide-react";

import { cn } from "@/lib/utils";
import { citationLabel, evidenceAnchor } from "@/lib/format";
import type { CaseDetail, CaseSummary } from "@/lib/types";

const CONFIDENCE_LEVEL: Record<CaseSummary["confidence"], number> = { low: 1, medium: 2, high: 3 };

function Confidence({ value }: { value: CaseSummary["confidence"] }) {
  const level = CONFIDENCE_LEVEL[value] ?? 0;
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="flex h-3 items-end gap-0.5">
        {[1, 2, 3].map((n) => (
          <span
            key={n}
            className={cn("w-1 rounded-[1px]", n <= level ? "bg-advisory" : "bg-advisory/20")}
            style={{ height: `${n * 4}px` }}
          />
        ))}
      </span>
      <span className="capitalize">{value}</span>
    </span>
  );
}

function Citation({ id, known }: { id: string; known: boolean }) {
  const label = citationLabel(id);
  if (!known) {
    return (
      <span
        className="inline-flex h-6 items-center rounded-sm border border-dashed border-decline/50 px-1.5 font-mono text-xs text-decline"
        title={`${id} is not in this case's evidence`}
      >
        {label}
        <span className="sr-only"> (not found in evidence)</span>
      </span>
    );
  }
  return (
    <a
      href={`#${evidenceAnchor(id)}`}
      title={id}
      className="pressable inline-flex h-6 items-center rounded-sm border border-advisory/25 bg-surface px-1.5 font-mono text-xs text-advisory transition-colors duration-150 hover:border-advisory/60 hover:bg-advisory-soft"
    >
      <span className="sr-only">Evidence </span>
      {label}
    </a>
  );
}

/** Label + value on one 24px line, so every pair in the strip shares a baseline. */
function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex h-6 items-center gap-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}

/**
 * The AI summary. Visually set apart (dashed frame, its own indigo) because it is
 * advisory: it never changes a decision. Every risk factor cites evidence ids, which link
 * to the matching item further down the page.
 */
export function AiSummary({ detail }: { detail: CaseDetail }) {
  const s = detail.summary;
  const known = new Set(detail.evidence.map((e) => e.id));

  return (
    <section
      aria-labelledby="ai-summary-title"
      className="rounded-lg border border-dashed border-advisory/45 bg-advisory-soft/50"
    >
      <div className="flex min-h-12 flex-wrap items-center gap-x-3 gap-y-0.5 border-b border-dashed border-advisory/30 px-4 py-2.5 sm:px-5">
        <h2 id="ai-summary-title" className="flex items-center gap-2 text-base font-semibold text-advisory">
          <Sparkles aria-hidden className="size-4 shrink-0" />
          AI summary
        </h2>
        <p className="text-xs text-advisory sm:ml-auto">Advisory only. It never changes the decision.</p>
      </div>

      {s ? (
        <div className="space-y-4 px-4 py-4 sm:px-5">
          <p className="max-w-[72ch] text-base text-pretty">{s.summary}</p>

          <dl className="flex flex-wrap gap-x-8 gap-y-1 text-sm">
            <Fact label="Confidence">
              <Confidence value={s.confidence} />
            </Fact>
            <Fact label="Suggests">
              <span className="capitalize">{s.recommended_action}</span>
            </Fact>
          </dl>

          {s.risk_factors.length > 0 ? (
            <div>
              <h3 className="mb-1 text-sm font-medium">Risk factors</h3>
              <ul className="divide-y divide-dashed divide-advisory/20 border-y border-dashed border-advisory/20">
                {s.risk_factors.map((f, i) => (
                  <li
                    key={i}
                    className="flex flex-col gap-2 py-2.5 sm:flex-row sm:items-start sm:justify-between sm:gap-6"
                  >
                    <p className="max-w-[68ch] text-sm leading-6">{f.claim}</p>
                    {f.evidence_ids.length > 0 ? (
                      <div
                        className="flex shrink-0 flex-wrap gap-1 sm:max-w-[50%] sm:justify-end"
                        aria-label="Cited evidence"
                      >
                        {f.evidence_ids.map((id) => (
                          <Citation key={id} id={id} known={known.has(id)} />
                        ))}
                      </div>
                    ) : (
                      <span className="shrink-0 text-xs leading-6 text-muted-foreground">No citation</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {detail.llm_model || detail.prompt_version ? (
            <p className="text-xs text-muted-foreground">
              Written by <span translate="no" className="font-mono">{detail.llm_model ?? "unknown model"}</span>
              {detail.prompt_version ? (
                <>
                  {" "}with prompt <span translate="no" className="font-mono">{detail.prompt_version}</span>
                </>
              ) : null}
            </p>
          ) : null}
        </div>
      ) : (
        <div className="space-y-1.5 px-4 py-4 text-sm sm:px-5">
          <p className="flex items-start gap-2">
            {detail.status === "open" || detail.status === "summarizing" ? (
              <>
                <span aria-hidden className="mt-2 size-1.5 shrink-0 animate-pulse rounded-full bg-advisory" />
                The summary is still being written. The evidence below is complete, so you can work the case now.
              </>
            ) : (
              "This case has no AI summary. Work it from the evidence below."
            )}
          </p>
          {detail.last_error ? (
            <p className="text-xs text-muted-foreground">
              Last attempt failed ({detail.attempts} {detail.attempts === 1 ? "attempt" : "attempts"}):{" "}
              <span translate="no" className="font-mono">{detail.last_error}</span>
            </p>
          ) : null}
        </div>
      )}
    </section>
  );
}
