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

/** Append-only action history, oldest first, starting with the case opening. */
export function CaseTimeline({ detail, me }: { detail: CaseDetail; me: string }) {
  return (
    <section aria-labelledby="timeline-title" className="rounded-lg border bg-surface">
      <h2 id="timeline-title" className="border-b px-4 py-3 text-base font-semibold">
        History
      </h2>
      <ol className="px-4 py-3">
        <li className="relative pb-4 pl-5 before:absolute before:top-3 before:bottom-0 before:left-[3px] before:w-px before:bg-border last:pb-0 last:before:hidden">
          <span aria-hidden className="absolute top-1.5 left-0 size-[7px] rounded-full bg-foreground" />
          <p className="text-sm font-medium">Case opened</p>
          <p className="text-xs text-muted-foreground">
            <time dateTime={detail.created_at}>{formatDateTime(detail.created_at)}</time>
          </p>
        </li>
        {detail.actions.map((a, i) => (
          <li
            key={`${a.created_at ?? ""}-${i}`}
            className="relative pb-4 pl-5 before:absolute before:top-3 before:bottom-0 before:left-[3px] before:w-px before:bg-border last:pb-0 last:before:hidden"
          >
            <span aria-hidden className={cn("absolute top-1.5 left-0 size-[7px] rounded-full", DOT[a.action])} />
            <p className="text-sm">
              <span className="font-medium">{ACTION_LABEL[a.action]}</span>
              <span className="text-muted-foreground"> by </span>
              <Actor record={a} me={me} />
            </p>
            {a.from_status !== a.to_status ? (
              <p className="text-xs text-muted-foreground">
                {STATUS_LABEL[a.from_status]} to {STATUS_LABEL[a.to_status]}
              </p>
            ) : null}
            {a.note ? (
              <p className="mt-1.5 rounded-sm bg-muted/60 px-2.5 py-1.5 text-sm break-words whitespace-pre-line">{a.note}</p>
            ) : null}
            <p className="mt-1 text-xs text-muted-foreground">
              {a.created_at ? <time dateTime={a.created_at}>{formatDateTime(a.created_at)}</time> : "Time not recorded"}
            </p>
          </li>
        ))}
      </ol>
      {detail.actions.length === 0 ? (
        <p className="border-t px-4 py-3 text-xs text-muted-foreground">No analyst actions yet.</p>
      ) : null}
    </section>
  );
}
