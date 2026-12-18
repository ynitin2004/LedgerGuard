import { FileText } from "lucide-react";

import { AdvisoryBadge } from "@/components/advisory";
import { DECISION_VERB } from "@/components/case-badges";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { citationLabel, evidenceAnchor, formatValue } from "@/lib/format";
import type { CaseDetail, CaseSummary, Decision } from "@/lib/types";

const CONFIDENCE_LEVEL: Record<CaseSummary["confidence"], number> = { low: 1, medium: 2, high: 3 };

/** The model as analysts know it: the provider's model id, or "mock" for the offline provider. */
export function modelLabel(model: string | null): string | null {
  if (!model) return null;
  return /mock/i.test(model) ? "mock" : model;
}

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

/**
 * A citation chip. It points at the evidence item on the Evidence tab: a document navigation
 * (not a client transition) so the browser applies :target and the item flashes once.
 */
function Citation({ id, known, base }: { id: string; known: boolean; base: string }) {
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
      href={`${base}?view=evidence#${evidenceAnchor(id)}`}
      title={`Go to evidence ${id}`}
      className="pressable inline-flex h-6 items-center rounded-sm border border-advisory/30 bg-background/40 px-1.5 font-mono text-xs text-advisory transition-colors duration-150 hover:border-advisory/70 hover:bg-advisory-soft"
    >
      <span className="sr-only">Evidence </span>
      {label}
    </a>
  );
}

const FRAME = "rounded-lg border border-dashed border-advisory/40 bg-advisory-soft/40";

/**
 * When no AI summary exists and none is coming (needs_review: the LLM failed, timed out or
 * the budget was spent), the console writes a plain template from the evidence instead. It is
 * labelled as a template, never as AI.
 */
function TemplateSummary({ detail, rules }: { detail: CaseDetail; rules: Record<string, string> }) {
  const hits = detail.evidence.filter((e) => e.kind === "rule_hit").map((e) => formatValue(e.rule));
  const verb: Record<Decision, string> = { decline: "declined", review: "sent to review", approve: "approved" };
  const score = detail.score === null ? "no recorded score" : `a combined score of ${detail.score.toFixed(3)}`;
  return (
    <section aria-labelledby="ai-summary-title" className="rounded-lg border bg-surface">
      <div className="flex min-h-12 flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-2.5 sm:px-5">
        <h2 id="ai-summary-title" className="flex items-center gap-2 text-base font-semibold">
          <FileText aria-hidden className="size-4 text-muted-foreground" />
          Template summary (AI unavailable)
        </h2>
        <span className="text-xs text-muted-foreground sm:ml-auto">Written by the console from the evidence, not by AI</span>
      </div>
      <div className="space-y-3 px-4 py-4 sm:px-5">
        <p className="max-w-[72ch] text-base text-pretty">
          The engine {verb[detail.decision]} this payment with {score}.{" "}
          {hits.length
            ? `${hits.length === 1 ? "One rule" : `${hits.length} rules`} fired: ${hits.join(", ")}.`
            : "No rule fired; the model score decided."}
        </p>
        {hits.length ? (
          <ul className="space-y-1 text-sm text-muted-foreground">
            {hits.map((h) => (
              <li key={h}>
                <span translate="no" className="font-mono text-xs text-foreground">{h}</span> {rules[h] ? `· ${rules[h]}` : null}
              </li>
            ))}
          </ul>
        ) : null}
        {detail.last_error ? (
          <p className="text-xs text-muted-foreground">
            The AI summary failed after {detail.attempts} {detail.attempts === 1 ? "attempt" : "attempts"}:{" "}
            <span translate="no" className="font-mono">{detail.last_error}</span>
          </p>
        ) : null}
      </div>
    </section>
  );
}

/**
 * The AI summary. Set apart (dashed lilac frame, the "AI · advisory" badge with the model)
 * because it is advisory: it never changes a decision. Every claim cites evidence ids; each
 * chip jumps to the cited item on the Evidence tab.
 */
export function AiSummary({ detail, rules }: { detail: CaseDetail; rules: Record<string, string> }) {
  const s = detail.summary;
  const known = new Set(detail.evidence.map((e) => e.id));
  const base = `/cases/${detail.id}`;
  const pending = detail.status === "open" || detail.status === "summarizing";

  if (!s && !pending) return <TemplateSummary detail={detail} rules={rules} />;

  return (
    <section aria-labelledby="ai-summary-title" className={FRAME}>
      <div className="flex min-h-12 flex-wrap items-center gap-x-3 gap-y-1 border-b border-dashed border-advisory/30 px-4 py-2.5 sm:px-5">
        <h2 id="ai-summary-title" className="text-base font-semibold">
          AI summary
        </h2>
        <AdvisoryBadge model={s ? modelLabel(detail.llm_model) : null} />
        <p className="text-xs text-muted-foreground sm:ml-auto">It never changes the decision.</p>
      </div>

      {s ? (
        <div className="space-y-4 px-4 py-4 sm:px-5">
          <p className="max-w-[72ch] text-base text-pretty">{s.summary}</p>

          {s.risk_factors.length > 0 ? (
            <div>
              <h3 className="mb-1 text-xs font-medium text-muted-foreground">Claims and the evidence they cite</h3>
              <ul className="divide-y divide-dashed divide-advisory/20 border-y border-dashed border-advisory/20">
                {s.risk_factors.map((f, i) => (
                  <li key={i} className="flex flex-col gap-2 py-2.5 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
                    <p className="max-w-[68ch] text-sm leading-6">{f.claim}</p>
                    {f.evidence_ids.length > 0 ? (
                      <div className="flex shrink-0 flex-wrap gap-1 sm:max-w-[50%] sm:justify-end" aria-label="Cited evidence">
                        {f.evidence_ids.map((id) => (
                          <Citation key={id} id={id} known={known.has(id)} base={base} />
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

          <dl className="flex flex-wrap gap-x-8 gap-y-1 text-sm">
            <div className="flex h-6 items-center gap-2">
              <dt className="text-muted-foreground">Confidence</dt>
              <dd className="font-medium">
                <Confidence value={s.confidence} />
              </dd>
            </div>
            <div className="flex h-6 items-center gap-2">
              <dt className="text-muted-foreground">Suggests</dt>
              <dd className="font-medium capitalize">
                {s.recommended_action in DECISION_VERB ? DECISION_VERB[s.recommended_action as Decision] : s.recommended_action}
              </dd>
            </div>
            {detail.prompt_version ? (
              <div className="flex h-6 items-center gap-2">
                <dt className="text-muted-foreground">Prompt</dt>
                <dd translate="no" className="font-mono text-xs">{detail.prompt_version}</dd>
              </div>
            ) : null}
          </dl>
        </div>
      ) : (
        <div className="space-y-3 px-4 py-4 sm:px-5" aria-busy="true">
          <p className="flex items-center gap-2 text-sm text-advisory">
            <span aria-hidden className="size-1.5 shrink-0 animate-pulse rounded-full bg-advisory" />
            {detail.status === "summarizing" ? "Writing the summary…" : "The summary is queued."} The evidence is complete, so
            you can work the case now.
          </p>
          <div aria-hidden className="space-y-2">
            <Skeleton className="h-4 w-11/12 bg-advisory/10" />
            <Skeleton className="h-4 w-4/5 bg-advisory/10" />
            <Skeleton className="h-4 w-2/3 bg-advisory/10" />
          </div>
        </div>
      )}
    </section>
  );
}
