import { Panel, PanelHeader } from "@/components/panel";
import { StatTile } from "@/components/stat";
import { formatCount, formatDateTime, formatDayUtc, humanizeKey } from "@/lib/format";
import { f1, fixed, metric, pct, text, weekCoverage } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import type { MetricRun, MetricWeek, ModelRole, RegisteredModel } from "@/lib/types";

const ROLE_LABEL: Record<ModelRole, string> = { active: "Active", shadow: "Shadow", inactive: "Inactive" };

export function RoleBadge({ role }: { role: ModelRole | string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded-sm px-1.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        role === "active"
          ? "bg-accent text-accent-foreground ring-primary/30"
          : role === "shadow"
            ? "border-dashed text-foreground ring-rule-strong"
            : "text-muted-foreground ring-border",
      )}
    >
      {ROLE_LABEL[role as ModelRole] ?? role}
    </span>
  );
}

/** Where the tile numbers come from: the decision policy if the artifact has it, else the model at 0.5. */
function pointMetrics(m: Record<string, unknown>) {
  const policy = metric(m, ["policy", "decline", "precision"]) !== null;
  const base = policy ? ["policy", "decline"] : ["model", "at_0_5"];
  return {
    source: policy ? "at the decline threshold" : "with the model alone at p ≥ 0.5",
    precisionDetail: policy ? "Declined payments that were fraud" : "Payments scored p ≥ 0.5 that were fraud",
    recallDetail: policy ? "Frauds that were declined" : "Frauds scored p ≥ 0.5",
    precision: metric(m, [...base, "precision"]),
    recall: metric(m, [...base, "recall"]),
  };
}

/**
 * Four held-out figures of the active model, as recorded in its artifact when it was
 * trained (not live performance: that is the weekly chart). F1 is computed here from the
 * precision and recall shown beside it; PR-AUC is the model's own.
 */
export function ModelTiles({ model }: { model: RegisteredModel }) {
  const m = model.training_metrics;
  const p = pointMetrics(m);
  const testRows = metric(m, ["test_rows"]);
  const days = metric(m, ["test_window_days"]);
  return (
    <Panel aria-labelledby="tiles-title">
      <PanelHeader
        id="tiles-title"
        title={
          <span>
            Active model <span className="font-mono">{model.model_version}</span>, held-out at training time
          </span>
        }
        aside={
          testRows !== null
            ? `${formatCount(testRows)} synthetic payments${days !== null ? `, last ${days} days` : ""}, ${p.source}`
            : p.source
        }
      />
      <dl className="grid grid-cols-2 lg:grid-cols-4 lg:divide-x max-lg:[&>div:nth-child(-n+2)]:border-b max-lg:[&>div:nth-child(odd)]:border-r">
        <StatTile label="Precision" value={pct(p.precision)} detail={p.precisionDetail} />
        <StatTile label="Recall" value={pct(p.recall)} detail={p.recallDetail} />
        <StatTile label="F1" value={pct(f1(p.precision, p.recall))} detail="Computed from precision and recall" />
        <StatTile label="PR-AUC" value={fixed(metric(m, ["model", "pr_auc"]), 4)} detail="Model score, all thresholds" />
      </dl>
    </Panel>
  );
}

/** The held-out table at the policy's thresholds (moved here from the Rules page). */
export function HeldOutTable({ model }: { model: RegisteredModel }) {
  const m = model.training_metrics;
  const rows = [
    { label: "Model alone, p ≥ 0.5", path: ["model", "at_0_5"] },
    { label: "Policy: decline", path: ["policy", "decline"] },
    { label: "Policy: review or decline", path: ["policy", "review_or_decline"] },
  ].filter((r) => metric(m, [...r.path, "precision"]) !== null);
  const trainedAt = model.trained_at;
  const policy = text((m.policy ?? {}) as Record<string, unknown>, "version");
  return (
    <Panel aria-labelledby="heldout-title" className="flex flex-col">
      <PanelHeader id="heldout-title" title="Held-out results by threshold" aside={policy ? <span className="font-mono">{policy}</span> : "Training time"} />
      <div className="flex-1 space-y-4 px-4 py-4 sm:px-5">
        {rows.length ? (
          <div className="-mx-4 overflow-x-auto sm:mx-0">
            <table className="w-full min-w-[30rem] text-sm">
              <caption className="sr-only">Precision, recall and false-positive rate at the policy thresholds, training time</caption>
              <thead className="text-xs text-muted-foreground">
                <tr className="border-b">
                  <th scope="col" className="py-2 pr-3 pl-4 text-left font-medium sm:pl-0">At</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Flagged</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Precision</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Recall</th>
                  <th scope="col" className="py-2 pr-4 pl-3 text-right font-medium sm:pr-0">FPR</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular">
                {rows.map((r) => {
                  const flagged = metric(m, [...r.path, "flagged"]);
                  return (
                    <tr key={r.label} className="border-b last:border-b-0">
                      <th scope="row" className="py-2.5 pr-3 pl-4 text-left font-sans font-normal sm:pl-0">{r.label}</th>
                      <td className="px-3 py-2.5 text-right">{flagged === null ? "—" : formatCount(flagged)}</td>
                      <td className="px-3 py-2.5 text-right">{fixed(metric(m, [...r.path, "precision"]), 3)}</td>
                      <td className="px-3 py-2.5 text-right">{fixed(metric(m, [...r.path, "recall"]), 3)}</td>
                      <td className="py-2.5 pr-4 pl-3 text-right sm:pr-0">{pct(metric(m, [...r.path, "fpr"]), 3)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">This model&apos;s artifact records no threshold results.</p>
        )}
        <p className="text-xs text-muted-foreground">
          {humanizeKey(model.algo)}
          {trainedAt ? <>, trained {formatDateTime(trainedAt)}</> : null}. All training and test data is synthetic: these
          numbers describe the generated data, not real-world fraud.
        </p>
      </div>
    </Panel>
  );
}

const COMPARE = [
  { key: "pr_auc", label: "PR-AUC", better: "higher" as const, digits: 4 },
  { key: "roc_auc", label: "ROC-AUC", better: "higher" as const, digits: 4 },
  { key: "brier", label: "Brier score", better: "lower" as const, digits: 4 },
];

/**
 * Challenger against champion, both on the champion's held-out window: the challenger's
 * artifact records the incumbent's numbers next to its own (`incumbent`, M12).
 */
export function ChallengerPanel({ challenger }: { challenger: RegisteredModel | undefined }) {
  const m = challenger?.training_metrics;
  const incumbent = m ? ((m.incumbent ?? null) as Record<string, unknown> | null) : null;
  const incumbentVersion = incumbent ? text(incumbent, "version") : null;

  return (
    <Panel aria-labelledby="challenger-title" className="flex flex-col">
      <PanelHeader id="challenger-title" title="Challenger against champion" aside="Held-out at training time, same window" />
      {challenger && incumbent ? (
        <div className="flex-1 space-y-4 px-4 py-4 sm:px-5">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <span className="inline-flex items-center gap-2">
              <span aria-hidden className="h-3 w-1 rounded-full bg-primary" />
              Champion <span className="font-mono">{incumbentVersion ?? "?"}</span>
            </span>
            <span className="inline-flex items-center gap-2">
              <span aria-hidden className="h-3 w-1 rounded-full bg-chart-neutral" />
              Challenger <span className="font-mono">{challenger.model_version}</span>
              <span className="text-muted-foreground">({humanizeKey(challenger.algo)})</span>
              <RoleBadge role={challenger.role} />
            </span>
          </div>
          <ul className="space-y-4">
            {COMPARE.map((c) => {
              const champ = metric(incumbent, [c.key]);
              const chall = metric(m, ["model", c.key]);
              if (champ === null && chall === null) return null;
              const scale = c.key === "brier" ? Math.max(champ ?? 0, chall ?? 0, 1e-9) : 1;
              const diff = champ !== null && chall !== null ? chall - champ : null;
              const wins = diff !== null && (c.better === "higher" ? diff > 0 : diff < 0);
              return (
                <li key={c.key} className="grid grid-cols-[7rem_1fr] items-center gap-x-4 gap-y-1.5 sm:grid-cols-[8rem_1fr_10.5rem]">
                  <span className="text-sm">
                    {c.label}
                    <span className="block text-xs text-muted-foreground">{c.better} is better</span>
                  </span>
                  <span className="space-y-1">
                    {[
                      { v: champ, cls: "bg-primary" },
                      { v: chall, cls: "bg-chart-neutral" },
                    ].map((b, i) => (
                      <span key={i} className="grid grid-cols-[1fr_3.75rem] items-center gap-2">
                        <span aria-hidden className="h-2 overflow-hidden rounded-full bg-muted">
                          <span
                            className={cn("block h-full rounded-r-[4px]", b.cls)}
                            style={{ width: b.v === null ? 0 : `max(2px, ${(b.v / scale) * 100}%)` }}
                          />
                        </span>
                        <span className="text-right font-mono text-xs tabular">{fixed(b.v, c.digits)}</span>
                      </span>
                    ))}
                  </span>
                  <span className="col-span-2 font-mono text-xs whitespace-nowrap tabular sm:col-span-1 sm:text-right">
                    {diff === null ? "—" : `${diff > 0 ? "+" : "−"}${Math.abs(diff).toFixed(c.digits)}`}
                    <span className={cn("ml-1.5 font-sans", wins ? "text-foreground" : "text-muted-foreground")}>
                      {diff === null ? "" : wins ? "challenger ahead" : "champion ahead"}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
          <p className="text-xs text-muted-foreground">
            The challenger scores every live decision in shadow and never decides. Its live numbers are the dashed line in
            the weekly chart.
          </p>
        </div>
      ) : (
        <p className="px-4 py-5 text-sm text-muted-foreground sm:px-5">
          No challenger is registered with a comparison against the active model.
        </p>
      )}
    </Panel>
  );
}

/** Every registered model, newest first. */
export function RegistryTable({ models }: { models: RegisteredModel[] }) {
  const sorted = models.toSorted((a, b) => (b.trained_at ?? "").localeCompare(a.trained_at ?? ""));
  return (
    <Panel aria-labelledby="registry-title">
      <PanelHeader id="registry-title" title="Registered models" aside={`${models.length} ${models.length === 1 ? "model" : "models"}`} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-sm">
          <caption className="sr-only">Registered models with their role and training-time PR-AUC</caption>
          <thead className="text-xs whitespace-nowrap text-muted-foreground">
            <tr className="border-b">
              <th scope="col" className="py-2.5 pr-3 pl-4 text-left font-medium sm:pl-5">Version</th>
              <th scope="col" className="px-3 py-2.5 text-left font-medium">Algorithm</th>
              <th scope="col" className="px-3 py-2.5 text-left font-medium">Role</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">PR-AUC at training</th>
              <th scope="col" className="px-3 py-2.5 text-left font-medium">Trained</th>
              <th scope="col" className="py-2.5 pr-4 pl-3 text-left font-medium sm:pr-5">Last activated</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((m) => (
              <tr key={m.model_version} className="border-b last:border-b-0">
                <th scope="row" className="py-2.5 pr-3 pl-4 text-left font-mono font-medium sm:pl-5">{m.model_version}</th>
                <td className="px-3 py-2.5 whitespace-nowrap">{humanizeKey(m.algo)}</td>
                <td className="px-3 py-2.5"><RoleBadge role={m.role} /></td>
                <td className="px-3 py-2.5 text-right font-mono tabular">{fixed(metric(m.training_metrics, ["model", "pr_auc"]), 4)}</td>
                <td className="px-3 py-2.5 whitespace-nowrap text-muted-foreground">{formatDateTime(m.trained_at)}</td>
                <td className="py-2.5 pr-4 pl-3 whitespace-nowrap text-muted-foreground sm:pr-5">{formatDateTime(m.activated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

const day = (iso: string) => formatDayUtc(Date.parse(`${iso}T00:00:00Z`));
const percent = (v: number) => `${(v * 100).toFixed(1)}%`;

/**
 * The call-out beside the chart: sentences filled in from the same weekly numbers by a fixed
 * template (no LLM), so it can never say more than the chart shows.
 */
export function callout(run: MetricRun): string[] {
  const active = run.models.find((m) => m.role === "active");
  const shadow = run.models.find((m) => m.role === "shadow");
  if (!active || active.weeks.length === 0) return ["This run has no weeks for the active model."];
  const weeks = active.weeks.toSorted((a, b) => a.week_start.localeCompare(b.week_start));
  // "Latest" figures come from the latest complete week; a partial week is only named as such.
  const { maturedUntil, isPartial } = weekCoverage(run);
  const complete = weeks.filter((w) => !isPartial(w.week_start));
  const partial = weeks.filter((w) => isPartial(w.week_start));
  const latest = [...complete].reverse().find((w) => w.frauds > 0) ?? complete.at(-1);
  const out: string[] = [];
  const partialNote =
    partial.length === 0
      ? null
      : `The week of ${day(partial[0].week_start)}${partial.length > 1 ? ` and ${partial.length - 1} after it` : ""} ${partial.length === 1 ? "is" : "are"} partial (payments up to ${formatDayUtc(maturedUntil - 1)}), so ${partial.length === 1 ? "it is" : "they are"} left out of these figures.`;
  if (!latest) {
    out.push(`This run has no complete week yet.${partialNote ? ` ${partialNote}` : ""}`);
    return out;
  }

  const payments = (n: number) => `${formatCount(n)} ${n === 1 ? "payment" : "payments"}`;
  const decided = (w: MetricWeek) =>
    w.precision_decline === null
      ? `declined ${payments(w.declined)}, so precision at decline is undefined`
      : w.declined === 1
        ? `declined 1 payment, ${w.precision_decline === 1 ? "labelled fraud" : "not labelled fraud"}`
        : `declined ${payments(w.declined)}, ${percent(w.precision_decline)} of them labelled fraud`;
  // Weeks without a labelled fraud have no recall; say so when an older week is quoted instead.
  const which = latest === complete.at(-1) ? "," : ", the latest complete week with a labelled fraud,";
  out.push(
    `In the week of ${day(latest.week_start)}${which} the active model ${active.model_version} ${decided(latest)}` +
      (latest.recall_decline === null
        ? "."
        : `, and caught ${percent(latest.recall_decline)} of the ${formatCount(latest.frauds)} labelled ${latest.frauds === 1 ? "fraud" : "frauds"} at decline.`),
  );

  const sw = shadow?.weeks.find((w) => w.week_start === latest.week_start);
  if (shadow && sw && sw.precision_decline !== null && sw.recall_decline !== null) {
    out.push(
      `The shadow model ${shadow.model_version} would have reached ${percent(sw.precision_decline)} precision and ${percent(sw.recall_decline)} recall at decline that week.`,
    );
  }

  if (partialNote) out.push(partialNote);

  const degraded = weeks.filter((w) => w.degraded);
  out.push(
    degraded.length === 0
      ? `No week of ${weeks.length} is marked degraded.`
      : `${degraded.length} of ${weeks.length} weeks ${degraded.length === 1 ? "is" : "are"} marked degraded, the latest in the week of ${day(degraded[degraded.length - 1].week_start)}.`,
  );
  out.push(
    `Labels are those known on ${formatDateTime(run.cutoff)}; payments younger than ${run.maturity_days} days are left out.`,
  );
  return out;
}
