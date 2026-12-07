import type { ReactNode } from "react";

import { Panel, PanelHeader } from "@/components/panel";
import { formatDateTime, formatCount, humanizeKey } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { RiskConfig, RiskRule, RuleCondition } from "@/lib/types";

/* ---------- helpers -------------------------------------------------------- */

const OP: Record<string, string> = { ">=": "≥", "<=": "≤", "==": "=", "!=": "≠", ">": ">", "<": "<" };
const num = new Intl.NumberFormat("en-US", { maximumFractionDigits: 6 });

export function conditionText(c: RuleCondition): string {
  return `${c.feature} ${OP[c.op] ?? c.op} ${num.format(c.value)}`;
}

/** Reads a nested metric (`["model", "at_0_5", "precision"]`) without trusting its shape. */
function metric(source: Record<string, unknown>, path: string[]): number | null {
  let cur: unknown = source;
  for (const key of path) {
    if (typeof cur !== "object" || cur === null) return null;
    cur = (cur as Record<string, unknown>)[key];
  }
  return typeof cur === "number" && Number.isFinite(cur) ? cur : null;
}

function text(source: Record<string, unknown>, key: string): string | null {
  const v = source[key];
  return typeof v === "string" || typeof v === "number" ? String(v) : null;
}

const fixed = (v: number | null, digits: number) => (v === null ? "—" : v.toFixed(digits));
const pct = (v: number | null, digits = 2) => (v === null ? "—" : `${(v * 100).toFixed(digits)}%`);

/* ---------- version + read-only note ------------------------------------- */

export function PolicyVersion({ config }: { config: RiskConfig }) {
  const parts = [
    { label: "Rules", value: `rules@${config.rules.version}` },
    { label: "Model", value: `model@${config.model.version}` },
    { label: "Thresholds", value: `thresholds@${config.thresholds.version}` },
  ];
  return (
    <Panel aria-labelledby="version-title">
      <div className="flex flex-col gap-4 px-4 py-4 sm:px-5 lg:flex-row lg:items-center lg:gap-8">
        <div className="min-w-0 space-y-2">
          <h2 id="version-title" className="text-sm text-muted-foreground">
            Policy version in service
          </h2>
          <p translate="no" className="font-mono text-base break-all sm:text-lg">
            {config.policy_version}
          </p>
          <dl className="flex flex-wrap gap-2">
            {parts.map((p) => (
              <div key={p.label} className="inline-flex h-7 items-center gap-2 rounded-sm border px-2 text-xs">
                <dt className="text-muted-foreground">{p.label}</dt>
                <dd translate="no" className="font-mono">
                  {p.value}
                </dd>
              </div>
            ))}
          </dl>
        </div>
        <p className="max-w-[60ch] border-rule-strong text-sm text-muted-foreground lg:ml-auto lg:border-l lg:pl-6">
          Read-only. A released rule set, threshold file or model never changes: a change ships as a new version
          (ADR-020). Every decision stores the versions that made it, so any past decision replays exactly.
        </p>
      </div>
    </Panel>
  );
}

/* ---------- threshold scale ------------------------------------------------ */

/**
 * The 0-1 combined score with the two thresholds, and under it each soft rule's weight on
 * the same scale, so it is visible which rules alone push a payment into review.
 */
export function ThresholdScale({ config }: { config: RiskConfig }) {
  const { review_threshold: review, decline_threshold: decline } = config.thresholds;
  const soft = config.rules.rules.filter((r) => r.severity === "soft").toSorted((a, b) => b.weight - a.weight);
  const hard = config.rules.rules.filter((r) => r.severity === "hard");
  const at = (v: number) => `${Math.min(1, Math.max(0, v)) * 100}%`;
  const zones = [
    { from: 0, to: review, label: "Approve", cls: "bg-approve-soft text-approve" },
    { from: review, to: decline, label: "Review", cls: "bg-review-soft text-review" },
    { from: decline, to: 1, label: "Decline", cls: "bg-decline-soft text-decline" },
  ];

  return (
    <Panel aria-labelledby="scale-title">
      <PanelHeader id="scale-title" title="From score to decision" aside={`thresholds@${config.thresholds.version}`} />
      <div className="space-y-6 px-4 py-5 sm:px-5">
        <p className="font-mono text-sm break-words">
          combined = clamp(model_score + Σ soft-rule weights, 0, 1)
        </p>

        <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-[11rem_1fr]">
          {/* Zone bar */}
          <span className="mb-1.5 self-center text-xs text-muted-foreground sm:mb-0">Combined score</span>
          <div className="relative">
            <div className="flex h-9 gap-0.5 overflow-hidden rounded-md">
              {zones.map((z) => (
                <div
                  key={z.label}
                  className={cn("flex items-center px-2 text-xs font-medium sm:text-sm", z.cls)}
                  style={{ width: at(z.to - z.from) }}
                >
                  <span className="truncate">{z.label}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Soft rule weights on the same scale */}
          {soft.map((r) => (
            <RuleWeight key={r.code} rule={r} review={review} decline={decline} />
          ))}

          {/* Axis */}
          <span className="max-sm:hidden" />
          <div aria-hidden className="relative mt-1 h-4 font-mono text-2xs text-muted-foreground tabular">
            {[0, review, decline, 1].map((v) => (
              <span
                key={v}
                className={cn("absolute", v === 0 ? "" : v === 1 ? "-translate-x-full" : "-translate-x-1/2")}
                style={{ left: at(v) }}
              >
                {v.toFixed(2)}
              </span>
            ))}
          </div>
        </div>

        <div className="grid gap-3 text-sm text-muted-foreground md:grid-cols-2 md:gap-6">
          <p>
            A payment is sent to <span className="text-review">review</span> at {review.toFixed(2)} and{" "}
            <span className="text-decline">declined</span> at {decline.toFixed(2)}. Soft rules add their weight to
            the model&apos;s score; {soft[0] ? <span className="font-mono text-foreground">{soft[0].code}</span> : null}{" "}
            {soft[0] && soft[0].weight >= review ? "alone is enough to reach review." : null}
          </p>
          {hard.length ? (
            <p>
              Hard rules decline regardless of the score:{" "}
              {hard.map((r, i) => (
                <span key={r.code}>
                  <span className="font-mono text-foreground">{r.code}</span>
                  {i < hard.length - 1 ? " and " : "."}
                </span>
              ))}
            </p>
          ) : null}
        </div>
      </div>
    </Panel>
  );
}

function RuleWeight({ rule, review, decline }: { rule: RiskRule; review: number; decline: number }) {
  const w = Math.min(1, Math.max(0, rule.weight));
  return (
    <>
      <span className="mt-4 truncate font-mono text-xs sm:mt-3" title={rule.code}>
        {rule.code}
      </span>
      <div className="relative mt-1 h-5 sm:mt-3">
        {/* Threshold guides continue down through the weight rows. */}
        {[review, decline].map((t) => (
          <span key={t} aria-hidden className="absolute -top-3 -bottom-0 w-px bg-rule-strong" style={{ left: `${t * 100}%` }} />
        ))}
        <span
          aria-hidden
          className="absolute top-1/2 left-0 h-2 -translate-y-1/2 rounded-r-[4px] bg-chart-neutral"
          style={{ width: `max(2px, ${w * 100}%)` }}
        />
        <span
          className={cn(
            "absolute top-1/2 -translate-y-1/2 font-mono text-xs whitespace-nowrap tabular",
            w > 0.85 ? "-translate-x-[calc(100%+6px)]" : "translate-x-1.5",
          )}
          style={{ left: `${w * 100}%` }}
        >
          +{rule.weight.toFixed(2)}
        </span>
      </div>
    </>
  );
}

/* ---------- rules table ---------------------------------------------------- */

function Severity({ rule }: { rule: RiskRule }) {
  return rule.severity === "hard" ? (
    <span className="inline-flex h-5 items-center rounded-sm bg-decline-soft px-1.5 text-xs font-medium whitespace-nowrap text-decline ring-1 ring-decline/25 ring-inset">
      Hard: declines
    </span>
  ) : (
    <span className="inline-flex h-5 items-center rounded-sm px-1.5 text-xs whitespace-nowrap text-muted-foreground ring-1 ring-rule-strong ring-inset">
      Soft: adds weight
    </span>
  );
}

function Conditions({ when }: { when: RuleCondition[] }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {when.map((c, i) => (
        <span key={i} className="inline-flex items-center gap-1.5">
          {i > 0 ? <span className="text-xs text-muted-foreground">and</span> : null}
          <code translate="no" className="inline-flex h-6 items-center rounded-sm border bg-background px-1.5 font-mono text-xs whitespace-nowrap">
            {conditionText(c)}
          </code>
        </span>
      ))}
    </span>
  );
}

export function RulesTable({ config }: { config: RiskConfig }) {
  const rules = config.rules.rules;
  return (
    <Panel aria-labelledby="rules-title">
      <PanelHeader
        id="rules-title"
        title="Rules"
        aside={
          <>
            <span translate="no" className="font-mono">rules@{config.rules.version}</span>, {rules.length} rules
          </>
        }
      />
      {/* Wide screens: a real table. */}
      <div className="hidden md:block">
        <table className="w-full text-sm">
          <caption className="sr-only">Risk rules in rules@{config.rules.version}</caption>
          <thead className="text-xs text-muted-foreground">
            <tr className="border-b">
              <th scope="col" className="py-2.5 pr-3 pl-5 text-left font-medium">Rule</th>
              <th scope="col" className="px-3 py-2.5 text-left font-medium">Kind</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Weight</th>
              <th scope="col" className="px-3 py-2.5 text-left font-medium">Fires when</th>
              <th scope="col" className="py-2.5 pr-5 pl-3 text-left font-medium">What it catches</th>
            </tr>
          </thead>
          <tbody>
            {rules.map((r) => (
              <tr key={r.code} className="border-b align-top last:border-b-0">
                <th scope="row" translate="no" className="py-3 pr-3 pl-5 text-left font-mono text-[0.8125rem] font-medium whitespace-nowrap">
                  {r.code}
                </th>
                <td className="px-3 py-3"><Severity rule={r} /></td>
                <td className="px-3 py-3 text-right font-mono tabular">
                  {r.severity === "soft" ? `+${r.weight.toFixed(2)}` : <span className="text-muted-foreground">—</span>}
                </td>
                <td className="px-3 py-3"><Conditions when={r.when} /></td>
                <td className="max-w-[44ch] py-3 pr-5 pl-3 text-muted-foreground">{r.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {/* Phones: one block per rule, same facts in the same order. */}
      <ol className="divide-y md:hidden">
        {rules.map((r) => (
          <li key={r.code} className="space-y-2.5 px-4 py-4">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <span translate="no" className="font-mono text-[0.8125rem] font-medium">{r.code}</span>
              <Severity rule={r} />
              {r.severity === "soft" ? (
                <span className="ml-auto font-mono text-sm tabular">+{r.weight.toFixed(2)}</span>
              ) : null}
            </div>
            <Conditions when={r.when} />
            <p className="text-sm text-muted-foreground">{r.description}</p>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

/* ---------- model card ----------------------------------------------------- */

export function Coefficients({ config }: { config: RiskConfig }) {
  const rows = Object.entries(config.model.coefficients).toSorted((a, b) => b[1] - a[1]);
  const max = Math.max(1e-9, ...rows.map(([, v]) => Math.abs(v)));
  return (
    <Panel aria-labelledby="coef-title" className="flex flex-col">
      <PanelHeader id="coef-title" title="Model coefficients" aside={`model@${config.model.version}, standardised features`} />
      <div className="flex-1 space-y-4 px-4 py-4 sm:px-5">
        <div className="flex justify-between text-xs text-muted-foreground">
          <span>Lowers the score</span>
          <span>Raises the score</span>
        </div>
        <ul aria-label="Coefficients, largest first" className="space-y-2.5">
          {rows.map(([feature, v]) => {
            const width = `${(Math.abs(v) / max) * 50}%`;
            return (
              <li key={feature} className="grid grid-cols-[minmax(0,9.5rem)_1fr_4.5rem] items-center gap-3 sm:grid-cols-[11rem_1fr_5rem]">
                <span className="truncate font-mono text-xs" title={feature}>
                  {feature}
                </span>
                <span aria-hidden className="relative h-4">
                  <span className="absolute inset-y-0 left-1/2 w-px bg-rule-strong" />
                  <span
                    className={cn(
                      "absolute top-1/2 h-2 -translate-y-1/2 bg-chart-neutral",
                      v >= 0 ? "left-1/2 rounded-r-[4px]" : "right-1/2 rounded-l-[4px]",
                    )}
                    style={{ width, minWidth: "1px" }}
                  />
                </span>
                <span className="text-right font-mono text-xs tabular">
                  {v >= 0 ? "+" : "−"}
                  {Math.abs(v) < 0.001 ? Math.abs(v).toExponential(1) : Math.abs(v).toFixed(3)}
                </span>
              </li>
            );
          })}
        </ul>
        <p className="text-xs text-muted-foreground">
          Logistic regression: each coefficient is the change in log-odds for one standard deviation of the feature.
          Intercept <span className="font-mono text-foreground">{config.model.intercept.toFixed(3)}</span>. The
          model is exported as JSON and scored with a dot product in pure Python; it never decides alone.
        </p>
      </div>
    </Panel>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="mt-1 font-mono text-[1.75rem] leading-9 font-medium tracking-tight">{value}</dd>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-h-9 items-baseline gap-3 py-1.5">
      <dt className="w-36 shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

export function ModelMetrics({ config }: { config: RiskConfig }) {
  const m = config.model.metrics;
  const t = config.model.training;
  const testRows = metric(m, ["test_rows"]);
  const trainRows = metric(m, ["train_rows"]);
  const testFraud = metric(m, ["test_fraud_rate"]);
  const days = metric(m, ["test_window_days"]);
  const gb = metric(m, ["gradient_boosting_pr_auc"]);
  const parity = metric(m, ["parity_max_abs_diff"]);
  const trainedAt = text(t, "trained_at");

  const rows = [
    { label: "Model alone, p ≥ 0.5", path: ["model", "at_0_5"] },
    { label: "Policy: decline", path: ["policy", "decline"] },
    { label: "Policy: review or decline", path: ["policy", "review_or_decline"] },
  ];

  return (
    <Panel aria-labelledby="metrics-title" className="flex flex-col">
      <PanelHeader
        id="metrics-title"
        title="Held-out results"
        aside={
          testRows !== null
            ? `Last ${days ?? "?"} days, ${formatCount(testRows)} synthetic payments, ${pct(testFraud, 3)} fraud`
            : "Synthetic test window"
        }
      />
      <div className="flex-1 space-y-5 px-4 py-4 sm:px-5">
        <dl className="grid grid-cols-2 gap-4">
          <Stat label="ROC-AUC" value={fixed(metric(m, ["model", "roc_auc"]), 4)} />
          <Stat label="PR-AUC" value={fixed(metric(m, ["model", "pr_auc"]), 4)} />
        </dl>

        <div className="-mx-4 overflow-x-auto sm:mx-0">
          <table className="w-full min-w-[30rem] text-sm">
            <caption className="sr-only">Precision, recall and false-positive rate at the policy thresholds</caption>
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
              {rows.map((r) => (
                <tr key={r.label} className="border-b last:border-b-0">
                  <th scope="row" className="py-2.5 pr-3 pl-4 text-left font-sans font-normal sm:pl-0">{r.label}</th>
                  <td className="px-3 py-2.5 text-right">
                    {(() => {
                      const f = metric(m, [...r.path, "flagged"]);
                      return f === null ? "—" : formatCount(f);
                    })()}
                  </td>
                  <td className="px-3 py-2.5 text-right">{fixed(metric(m, [...r.path, "precision"]), 3)}</td>
                  <td className="px-3 py-2.5 text-right">{fixed(metric(m, [...r.path, "recall"]), 3)}</td>
                  <td className="py-2.5 pr-4 pl-3 text-right sm:pr-0">{pct(metric(m, [...r.path, "fpr"]), 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <dl className="divide-y border-t text-sm">
          <Fact label="Algorithm">{humanizeKey(config.model.algo)}</Fact>
          {text(t, "estimator") ? <Fact label="Estimator"><span className="font-mono text-xs">{text(t, "estimator")}</span></Fact> : null}
          {trainRows !== null && testRows !== null ? (
            <Fact label="Rows">
              {formatCount(trainRows)} train, {formatCount(testRows)} test ({text(t, "split") ?? "time-based split"})
            </Fact>
          ) : null}
          {trainedAt ? <Fact label="Trained">{formatDateTime(trainedAt)}</Fact> : null}
          {parity !== null ? (
            <Fact label="Serving parity">
              max |Δ| <span className="font-mono">{parity.toExponential(1)}</span> vs scikit-learn
            </Fact>
          ) : null}
          {gb !== null ? (
            <Fact label="Challenger">
              Gradient boosting PR-AUC <span className="font-mono">{gb.toFixed(4)}</span>,{" "}
              {m.gradient_boosting_adopted === true ? "adopted" : "not adopted"}
            </Fact>
          ) : null}
        </dl>
        <p className="text-xs text-muted-foreground">
          All training and test data is synthetic: these numbers describe the generated data, not real-world fraud.
        </p>
      </div>
    </Panel>
  );
}
