import type { ReactNode } from "react";

import { DecisionBadge } from "@/components/case-badges";
import { cn } from "@/lib/utils";
import { evidenceAnchor, formatMoney, formatValue, humanizeKey } from "@/lib/format";
import type { Decision, EvidenceItem } from "@/lib/types";

/** Fields that are structure, not data, on every evidence item. */
const META_KEYS = new Set(["id", "kind"]);

function fields(item: EvidenceItem): [string, unknown][] {
  return Object.entries(item).filter(([k]) => !META_KEYS.has(k));
}

/** Wrapper that makes an evidence item a citation target (anchor + highlight on :target). */
function Anchor({
  item,
  as: Tag = "div",
  className,
  children,
}: {
  item: EvidenceItem;
  as?: "div" | "li" | "tr" | "blockquote";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Tag id={evidenceAnchor(item.id)} tabIndex={-1} className={cn("evidence-anchor rounded-sm", className)}>
      {children}
    </Tag>
  );
}

function Group({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  const id = `evidence-${title.toLowerCase().replace(/[^a-z]+/g, "-")}`;
  return (
    <section
      aria-labelledby={id}
      className="grid gap-3 border-t px-4 py-4 first:border-t-0 sm:px-5 md:grid-cols-[9.5rem_minmax(0,1fr)] md:gap-6"
    >
      <h3 id={id} className="text-sm font-medium">
        {title}
        {count !== undefined ? (
          <span className="ml-1.5 text-xs font-normal text-muted-foreground tabular">{count}</span>
        ) : null}
      </h3>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

function ScoresBlock({ item }: { item: EvidenceItem }) {
  const decision = item.decision;
  const isDecision = decision === "approve" || decision === "review" || decision === "decline";
  return (
    <Anchor item={item}>
      <dl className="grid grid-cols-3 gap-4">
        <div>
          <dt className="text-xs text-muted-foreground">Decision</dt>
          <dd className="mt-1">
            {isDecision ? <DecisionBadge decision={decision as Decision} /> : formatValue(decision)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Combined score</dt>
          <dd translate="no" className="mt-0.5 font-mono text-base tabular">{formatValue(item.combined_score)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Model score</dt>
          <dd translate="no" className="mt-0.5 font-mono text-base tabular">{formatValue(item.model_score)}</dd>
        </div>
      </dl>
    </Anchor>
  );
}

function KeyValues({ item }: { item: EvidenceItem }) {
  const rows = fields(item);
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">No values recorded.</p>;
  return (
    <Anchor item={item}>
      <dl className="grid gap-x-8 sm:grid-cols-2">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-baseline justify-between gap-4 border-b border-dotted py-1.5">
            <dt className="min-w-0 truncate text-muted-foreground" title={k}>
              {humanizeKey(k)}
            </dt>
            <dd translate="no" className="shrink-0 font-mono text-[0.8125rem] tabular">{formatValue(v)}</dd>
          </div>
        ))}
      </dl>
    </Anchor>
  );
}

function minutesBefore(value: unknown): string {
  if (typeof value !== "number") return "Earlier";
  if (value < 1) return "Under 1 min before";
  if (value < 60) return `${value} min before`;
  const h = Math.floor(value / 60);
  if (h < 48) return `${h} h ${value % 60} min before`;
  return `${Math.floor(h / 24)} d before`;
}

function PaymentsTable({ payment, prior }: { payment?: EvidenceItem; prior: EvidenceItem[] }) {
  const rows = [...(payment ? [payment] : []), ...prior];
  return (
    <div className="-mx-4 overflow-x-auto sm:mx-0">
      <table className="w-full min-w-[34rem] text-sm">
        <caption className="sr-only">This payment and the customer&apos;s earlier payments</caption>
        <thead className="text-left text-xs text-muted-foreground">
          <tr className="border-b">
            <th scope="col" className="sticky left-0 bg-surface py-1.5 pr-3 pl-4 font-medium sm:pl-0">When</th>
            <th scope="col" className="px-3 py-1.5 text-right font-medium">Amount</th>
            <th scope="col" className="px-3 py-1.5 font-medium">Merchant</th>
            <th scope="col" className="px-3 py-1.5 font-medium">Category</th>
            <th scope="col" className="py-1.5 pr-4 pl-3 font-medium sm:pr-0">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const current = r.kind === "payment";
            return (
              <Anchor key={r.id} item={r} as="tr" className={cn("border-b border-dotted last:border-0", current && "font-medium")}>
                <th scope="row" className="sticky left-0 bg-surface py-1.5 pr-3 pl-4 text-left font-[inherit] whitespace-nowrap sm:pl-0">
                  {current ? "This payment" : minutesBefore(r.minutes_before)}
                </th>
                <td className="px-3 py-1.5 text-right whitespace-nowrap tabular">
                  {formatMoney(r.amount_minor, r.currency)}
                </td>
                <td translate="no" className="px-3 py-1.5 font-mono text-[0.8125rem]">{formatValue(r.merchant)}</td>
                <td translate="no" className="px-3 py-1.5 font-mono text-[0.8125rem]">{formatValue(r.mcc)}</td>
                <td className="py-1.5 pr-4 pl-3 sm:pr-0">{formatValue(r.status)}</td>
              </Anchor>
            );
          })}
        </tbody>
      </table>
      {prior.length === 0 ? (
        <p className="px-4 pt-2 text-xs text-muted-foreground sm:px-0">No earlier payments by this customer.</p>
      ) : null}
    </div>
  );
}

const nf = new Intl.NumberFormat("en-US");

function MerchantBlock({ item }: { item: EvidenceItem }) {
  const merchantId = item.id.split(":")[1] ?? "";
  const count = (v: unknown) => (typeof v === "number" ? nf.format(v) : formatValue(v));
  return (
    <Anchor item={item}>
      <p className="mb-2 text-xs text-muted-foreground">
        Merchant <span translate="no" className="font-mono text-foreground">{merchantId}</span>, last 30 days
      </p>
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div>
          <dt className="text-xs text-muted-foreground">Payments from this client</dt>
          <dd className="mt-0.5 text-base tabular">{count(item.client_payments_30d)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Payments from this customer</dt>
          <dd className="mt-0.5 text-base tabular">{count(item.customer_payments_30d)}</dd>
        </div>
        <div>
          {/* The median is taken over every currency, so it stays in raw minor units. */}
          <dt className="text-xs text-muted-foreground">Median amount, minor units (all currencies)</dt>
          <dd className="mt-0.5 text-base tabular" title="Raw minor units, taken across all currencies">
            {count(item.median_amount_minor)}
          </dd>
        </div>
      </dl>
    </Anchor>
  );
}

function PolicyList({ items }: { items: EvidenceItem[] }) {
  return (
    <ul className="space-y-3">
      {items.map((p) => (
        <li key={p.id}>
          <Anchor item={p} as="blockquote" className="border-l-2 border-rule-strong py-0.5 pl-3">
            <p className="max-w-[72ch] text-sm text-pretty whitespace-pre-line">{formatValue(p.text)}</p>
            <footer translate="no" className="mt-1 font-mono text-xs text-muted-foreground">{p.id}</footer>
          </Anchor>
        </li>
      ))}
    </ul>
  );
}

/**
 * The evidence pack, grouped by kind. Every item carries the anchor that the AI summary's
 * citations point to, so a cited id is always one click from the fact behind it.
 */
export function Evidence({ items }: { items: EvidenceItem[] }) {
  const by = (kind: string) => items.filter((e) => e.kind === kind);
  const scores = by("scores");
  const rules = by("rule_hit");
  const features = by("features");
  const payment = items.find((e) => e.kind === "payment");
  const prior = by("prior_payment");
  const merchant = by("merchant_stats");
  const policy = by("policy");
  const knownKinds = new Set(["scores", "rule_hit", "features", "payment", "prior_payment", "merchant_stats", "policy"]);
  const other = items.filter((e) => !knownKinds.has(e.kind));

  return (
    <section aria-labelledby="evidence-title" className="rounded-lg border bg-surface">
      <div className="flex items-baseline gap-3 border-b px-4 py-3 sm:px-5">
        <h2 id="evidence-title" className="text-base font-semibold">
          Evidence
        </h2>
        <p className="text-xs text-muted-foreground tabular">
          {items.length} {items.length === 1 ? "item" : "items"}, as recorded for this case
        </p>
      </div>

      {scores.length > 0 ? (
        <Group title="Scores">
          <div className="space-y-4">
            {scores.map((s) => (
              <ScoresBlock key={s.id} item={s} />
            ))}
          </div>
        </Group>
      ) : null}

      <Group title="Rule hits" count={rules.length}>
        {rules.length > 0 ? (
          <ul className="flex flex-wrap gap-1.5">
            {rules.map((r) => (
              <Anchor key={r.id} item={r} as="li" className="rounded-sm border bg-muted/50 px-2 py-1 font-mono text-[0.8125rem]">
                {formatValue(r.rule)}
              </Anchor>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No rules fired. The decision came from the model score.</p>
        )}
      </Group>

      {features.map((f) => (
        <Group key={f.id} title="Features">
          <KeyValues item={f} />
        </Group>
      ))}

      <Group title="Payments" count={prior.length + (payment ? 1 : 0)}>
        <PaymentsTable payment={payment} prior={prior} />
      </Group>

      {merchant.map((m) => (
        <Group key={m.id} title="Merchant stats">
          <MerchantBlock item={m} />
        </Group>
      ))}

      {policy.length > 0 ? (
        <Group title="Handbook excerpts" count={policy.length}>
          <PolicyList items={policy} />
        </Group>
      ) : null}

      {other.length > 0 ? (
        <Group title="Other" count={other.length}>
          <div className="space-y-4">
            {other.map((o) => (
              <div key={o.id}>
                <p translate="no" className="mb-1 font-mono text-xs text-muted-foreground">{o.id}</p>
                <KeyValues item={o} />
              </div>
            ))}
          </div>
        </Group>
      ) : null}
    </section>
  );
}
