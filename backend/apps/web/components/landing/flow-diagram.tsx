import { Cpu, Database, Radio, Send, Server, Sparkles, UserCheck, Waypoints } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * How one payment flows. Two bands split by the commit: what runs inside the request, and
 * what runs from events afterwards. Drawn in HTML so it reflows: a row on wide screens, a
 * rail on narrow ones. Connectors are hairlines with a dot where they land.
 */

function Node({
  icon,
  title,
  children,
  tone = "default",
  className,
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  tone?: "default" | "atomic" | "advisory";
  className?: string;
}) {
  return (
    <div
      className={cn(
        "relative rounded-xl p-4 sm:p-5",
        tone === "default" && "bg-lp-paper ring-1 ring-lp-rule",
        tone === "atomic" && "bg-lp-night text-white",
        tone === "advisory" && "bg-[#f4f2ff] border border-dashed border-[#b9aef0]",
        className,
      )}
    >
      <div className="flex items-center gap-2.5">
        <span
          aria-hidden
          className={cn(
            "grid size-7 shrink-0 place-items-center rounded-md [&_svg]:size-3.5",
            tone === "atomic" ? "bg-white/10 text-[#86e6dc]" : "bg-lp-mat text-lp-ink",
            tone === "advisory" && "bg-[#e6e1ff] text-[#5b4bc4]",
          )}
        >
          {icon}
        </span>
        <h3 className="font-medium tracking-[-0.01em]">{title}</h3>
      </div>
      <div className={cn("mt-2.5 text-sm leading-[1.4rem]", tone === "atomic" ? "text-white/70" : "text-lp-quiet")}>
        {children}
      </div>
    </div>
  );
}

/** A hairline between two nodes: horizontal from lg up, vertical below. */
function Connector({ className }: { className?: string }) {
  return (
    <div aria-hidden className={cn("relative flex items-center justify-center", className)}>
      <span className="h-6 w-px bg-lp-ghost/60 lg:h-px lg:w-full" />
      <span className="absolute size-1.5 rounded-full bg-lp-ink max-lg:bottom-0 lg:right-0" />
    </div>
  );
}

const ROWS = ["transactions", "risk_decisions", "audit_events", "outbox_events"];

export function FlowDiagram() {
  return (
    <figure className="rounded-2xl bg-lp-mat/70 p-4 ring-1 ring-lp-rule sm:p-8">
      <figcaption className="sr-only">
        A payment request goes from the merchant to the API and the risk engine, and is written to Postgres in one
        transaction. After the commit, the outbox event goes through Redpanda to three consumers: the feature
        updater, the shadow scorer, the investigator and the webhook sender. The investigator’s cases reach the analyst console.
      </figcaption>

      {/* In the request */}
      <p className="mb-4 text-sm font-medium text-lp-quiet">Inside the request, up to the commit</p>
      <div className="grid gap-y-0 lg:grid-cols-[minmax(0,1fr)_2rem_minmax(0,1fr)_2rem_minmax(0,1fr)_2rem_minmax(0,1.35fr)] lg:items-center">
        <Node icon={<Send />} title="Merchant">
          Sends the payment with an API key and an idempotency key.
        </Node>
        <Connector />
        <Node icon={<Server />} title="API">
          Checks the key, claims the idempotency key, loads 30 days of history.
        </Node>
        <Connector />
        <Node icon={<Cpu />} title="Risk engine">
          Features, 9 rules, model v2 and explicit thresholds. Pure code, no I/O.
        </Node>
        <Connector />
        <Node icon={<Database />} title="Postgres, one transaction" tone="atomic">
          <p>All four rows commit together, or none do.</p>
          <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Rows written">
            {ROWS.map((r) => (
              <li key={r} translate="no" className="rounded-md bg-white/8 px-2 py-0.5 font-mono text-xs text-white/85">
                {r}
              </li>
            ))}
          </ul>
        </Node>
      </div>

      {/* The commit line */}
      <div className="my-6 flex items-center gap-3 sm:my-8" role="separator" aria-label="Commit">
        <span className="h-px flex-1 border-t border-dashed border-lp-ghost/70" />
        <span className="rounded-full bg-lp-paper px-3 py-1 text-xs font-medium text-lp-ink ring-1 ring-lp-rule">
          Commit. Everything below runs from events.
        </span>
        <span className="h-px flex-1 border-t border-dashed border-lp-ghost/70" />
      </div>

      {/* After the commit */}
      <p className="mb-4 text-sm font-medium text-lp-quiet">After the commit, at least once, deduplicated</p>
      <div className="grid lg:grid-cols-[minmax(0,1fr)_2rem_minmax(0,1.6fr)_2rem_minmax(0,1fr)] lg:items-center">
        <Node icon={<Radio />} title="Redpanda">
          The outbox publisher sends each committed event to the topic.
        </Node>
        <Connector />
        <ul className="space-y-2.5" aria-label="Consumers">
          <li>
            <Node icon={<Waypoints />} title="feature-updater" className="py-3 sm:py-3.5">
              Keeps velocity windows current in Redis.
            </Node>
          </li>
          <li>
            <Node icon={<Cpu />} title="shadow-scorer" className="py-3 sm:py-3.5">
              Scores each decision with the challenger model, after the commit.
            </Node>
          </li>
          <li>
            <Node icon={<Sparkles />} title="investigator" tone="advisory" className="py-3 sm:py-3.5">
              Opens the case and drafts a cited summary. Advisory only.
            </Node>
          </li>
          <li>
            <Node icon={<Send />} title="webhook-sender" className="py-3 sm:py-3.5">
              Signed webhooks to the merchant, with retries.
            </Node>
          </li>
        </ul>
        <Connector />
        <Node icon={<UserCheck />} title="Analyst console">
          An analyst assigns, notes, escalates, or overrides the decision as a new row.
        </Node>
      </div>
    </figure>
  );
}
