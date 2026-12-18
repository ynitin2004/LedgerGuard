import Link from "next/link";

import { Panel, PanelHeader } from "@/components/panel";
import { ScoreMeter } from "@/components/score-meter";
import { evidenceAnchor, formatDateTime, formatValue, personLabel } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import type { CaseDetail } from "@/lib/types";

const ACTION_VERB = {
  assign: "assigned the case",
  note: "commented",
  escalate: "escalated the case",
  approve: "approved the payment",
  decline: "declined the payment",
} as const;

/** The rules that fired on this payment, each with the description the engine serves. */
export function TriggeredReasons({ detail, rules }: { detail: CaseDetail; rules: Record<string, string> }) {
  const hits = detail.evidence.filter((e) => e.kind === "rule_hit");
  const base = `/cases/${detail.id}`;
  return (
    <Panel aria-labelledby="reasons-title">
      <PanelHeader
        id="reasons-title"
        title="Triggered reasons"
        aside={<span className="tabular">{hits.length ? `${hits.length} ${hits.length === 1 ? "rule" : "rules"} fired` : "No rule fired"}</span>}
      />
      {hits.length ? (
        <ul className="divide-y">
          {hits.map((r) => {
            const code = formatValue(r.rule);
            return (
              <li key={r.id} className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-baseline sm:gap-4 sm:px-5">
                <a
                  href={`${base}?view=evidence#${evidenceAnchor(r.id)}`}
                  translate="no"
                  className="w-44 shrink-0 font-mono text-code font-medium text-foreground underline-offset-4 hover:text-primary hover:underline"
                  title="Show this rule hit in the evidence"
                >
                  {code}
                </a>
                <p className="text-sm text-muted-foreground">{rules[code] ?? "No description served for this rule."}</p>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="px-4 py-4 text-sm text-muted-foreground sm:px-5">No rule fired. The model score decided.</p>
      )}
    </Panel>
  );
}

/** Score against the served cut-offs, the model's own score, and what's served now. */
export function RiskPanel({
  detail,
  thresholds,
  policy,
}: {
  detail: CaseDetail;
  thresholds: Thresholds | null;
  policy: string | null;
}) {
  const scores = detail.evidence.find((e) => e.kind === "scores");
  const raw = scores?.model_score;
  const parsed = typeof raw === "number" ? raw : typeof raw === "string" ? Number(raw) : NaN;
  const model = Number.isFinite(parsed) ? parsed : null;
  return (
    <Panel aria-labelledby="risk-title">
      <PanelHeader id="risk-title" title="Risk score" />
      <div className="space-y-4 px-4 py-4 sm:px-5">
        <ScoreMeter score={detail.score} thresholds={thresholds} variant="panel" />
        <dl className="space-y-1.5 border-t pt-3 text-sm">
          <div className="flex items-baseline justify-between gap-3">
            <dt className="text-muted-foreground">Combined score</dt>
            <dd className="font-mono tabular">{detail.score === null ? "—" : detail.score.toFixed(3)}</dd>
          </div>
          <div className="flex items-baseline justify-between gap-3">
            <dt className="text-muted-foreground">Model score</dt>
            <dd className="font-mono tabular">{model === null ? "—" : model.toFixed(3)}</dd>
          </div>
          {policy ? (
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-muted-foreground">Served now</dt>
              <dd translate="no" className="min-w-0 truncate font-mono text-xs" title={policy}>
                {policy}
              </dd>
            </div>
          ) : null}
        </dl>
      </div>
    </Panel>
  );
}

/** The last few entries of the timeline, with the way to the full Activity tab. */
export function RecentActivity({
  detail,
  me,
  emails,
}: {
  detail: CaseDetail;
  me: string;
  emails: ReadonlyMap<string, string>;
}) {
  const recent = detail.actions.slice(-3).reverse();
  return (
    <Panel aria-labelledby="recent-title">
      <PanelHeader
        id="recent-title"
        title="Latest activity"
        aside={
          <Link href={`/cases/${detail.id}?view=activity`} scroll={false} className="text-primary underline-offset-4 hover:underline">
            All activity
          </Link>
        }
      />
      {recent.length ? (
        <ul className="divide-y">
          {recent.map((a, i) => (
            <li key={i} className="px-4 py-2.5 sm:px-5">
              <p className="text-sm">
                <span className="font-medium">{personLabel(a.actor_id, me, emails)}</span> {ACTION_VERB[a.action]}
              </p>
              {a.note ? <p className="mt-0.5 line-clamp-2 text-sm text-muted-foreground">{a.note}</p> : null}
              <p className="text-xs text-muted-foreground">{a.created_at ? formatDateTime(a.created_at) : "Time not recorded"}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 py-3 text-sm text-muted-foreground sm:px-5">No analyst activity yet.</p>
      )}
    </Panel>
  );
}
