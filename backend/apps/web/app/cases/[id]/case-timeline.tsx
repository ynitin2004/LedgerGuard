import { Panel, PanelHeader } from "@/components/panel";
import { cn } from "@/lib/utils";
import { ACTION_LABEL, STATUS_LABEL, formatDateTime, shortId } from "@/lib/format";
import type { CaseActionRecord, CaseDetail } from "@/lib/types";

const DOT: Record<CaseActionRecord["action"], string> = {
  assign: "bg-primary",
  note: "bg-rule-strong",
  escalate: "bg-decline",
  approve: "bg-approve",
  decline: "bg-decline",
};

function Actor({ record, me }: { record: CaseActionRecord; me: string }) {
  if (record.actor_id === me) return <>You</>;
  return (
    <>
      <span className="capitalize">{record.actor_role}</span>{" "}
      <span translate="no" className="font-mono text-xs" title={record.actor_id}>
        {shortId(record.actor_id)}
      </span>
    </>
  );
}

/*
 * Geometry: the title line is 22px tall (text-sm), the dot is 8px, so the dot sits 7px
 * down and its centre (4px across) is where the rail runs. The rail starts under the dot
 * and runs to the next item's dot.
 */
const ITEM =
  "relative pb-5 pl-6 last:pb-0 before:absolute before:top-[15px] before:bottom-[-7px] before:left-[3.5px] before:w-px before:bg-border last:before:hidden";
const DOT_BASE = "absolute top-[7px] left-0 size-2 rounded-full ring-2 ring-surface";

/** Append-only action history, oldest first, starting with the case opening. */
export function CaseTimeline({ detail, me }: { detail: CaseDetail; me: string }) {
  return (
    <Panel aria-labelledby="timeline-title">
      <PanelHeader
        id="timeline-title"
        title="History"
        aside={
          <span className="tabular">
            {detail.actions.length === 0
              ? "No analyst actions yet"
              : `${detail.actions.length} ${detail.actions.length === 1 ? "action" : "actions"}`}
          </span>
        }
      />
      <ol className="px-4 py-4 sm:px-5">
        <li className={ITEM}>
          <span aria-hidden className={cn(DOT_BASE, "bg-foreground")} />
          <p className="text-sm font-medium">Case opened</p>
          <p className="text-xs text-muted-foreground">
            <time dateTime={detail.created_at}>{formatDateTime(detail.created_at)}</time>
          </p>
        </li>
        {detail.actions.map((a, i) => (
          <li key={`${a.created_at ?? ""}-${i}`} className={ITEM}>
            <span aria-hidden className={cn(DOT_BASE, DOT[a.action])} />
            <p className="text-sm">
              <span className="font-medium">{ACTION_LABEL[a.action]}</span>
              <span className="text-muted-foreground"> by </span>
              <Actor record={a} me={me} />
            </p>
            <p className="text-xs text-muted-foreground">
              {a.created_at ? <time dateTime={a.created_at}>{formatDateTime(a.created_at)}</time> : "Time not recorded"}
              {a.from_status !== a.to_status ? (
                <>
                  <span aria-hidden className="mx-1.5">/</span>
                  {STATUS_LABEL[a.from_status]} to {STATUS_LABEL[a.to_status]}
                </>
              ) : null}
            </p>
            {a.note ? (
              <p className="mt-2 rounded-md border bg-muted/50 px-3 py-2 text-sm break-words whitespace-pre-line">
                {a.note}
              </p>
            ) : null}
          </li>
        ))}
      </ol>
    </Panel>
  );
}
