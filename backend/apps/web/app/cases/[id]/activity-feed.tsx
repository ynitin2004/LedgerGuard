import { CommentBox } from "@/app/cases/[id]/comment-box";
import { Panel, PanelHeader } from "@/components/panel";
import { STATUS_LABEL, formatDateTime, personLabel } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CaseActionRecord, CaseDetail, Decision } from "@/lib/types";

const VERB: Record<CaseActionRecord["action"], string> = {
  assign: "assigned the case",
  note: "commented",
  escalate: "escalated the case",
  approve: "approved the payment",
  decline: "declined the payment",
};

const ENGINE_VERB: Record<Decision, string> = {
  decline: "declined the payment",
  review: "sent the payment to review",
  approve: "approved the payment",
};

const ENGINE_DOT: Record<Decision, string> = {
  decline: "bg-decline",
  review: "bg-review",
  approve: "bg-approve",
};

const DOT: Record<CaseActionRecord["action"], string> = {
  assign: "bg-primary",
  note: "bg-rule-strong",
  escalate: "bg-decline",
  approve: "bg-approve",
  decline: "bg-decline",
};

/*
 * Geometry: the title line is 22px tall (text-sm), the dot is 8px, so the dot sits 7px down
 * and its centre (4px across) is where the rail runs to the next item's dot.
 */
const ITEM =
  "relative pb-5 pl-6 last:pb-0 before:absolute before:top-[15px] before:bottom-[-7px] before:left-[3.5px] before:w-px before:bg-border last:before:hidden";
const DOT_BASE = "absolute top-[7px] left-0 size-2 rounded-full ring-2 ring-surface";

/**
 * One timeline for the case, oldest first: the engine's decision, the opening, assignments,
 * escalations, decisions and comments (a comment is a `note` action; an approve or decline
 * can carry one too). The comment box sits at the end, where the next entry will appear.
 */
export function ActivityFeed({
  detail,
  me,
  emails,
}: {
  detail: CaseDetail;
  me: string;
  emails: ReadonlyMap<string, string>;
}) {
  const count = detail.actions.length;
  return (
    <Panel aria-labelledby="activity-title">
      <PanelHeader
        id="activity-title"
        title="Activity"
        aside={<span className="tabular">{count === 0 ? "No analyst activity yet" : `${count} analyst ${count === 1 ? "entry" : "entries"}`}</span>}
      />
      <ol className="px-4 py-4 sm:px-5">
        <li className={ITEM}>
          <span aria-hidden className={cn(DOT_BASE, ENGINE_DOT[detail.decision])} />
          <p className="text-sm">
            <span className="font-medium">Engine</span> {ENGINE_VERB[detail.decision]}
            {detail.score !== null ? (
              <span className="text-muted-foreground">
                {" "}at score <span className="font-mono tabular">{detail.score.toFixed(3)}</span>
              </span>
            ) : null}
          </p>
          <p className="text-xs text-muted-foreground">
            {detail.payment_at ? <time dateTime={detail.payment_at}>{formatDateTime(detail.payment_at)}</time> : "Payment time not recorded"}
          </p>
        </li>
        <li className={ITEM}>
          <span aria-hidden className={cn(DOT_BASE, "bg-foreground")} />
          <p className="text-sm">
            <span className="font-medium">LedgerGuard</span> opened the case
          </p>
          <p className="text-xs text-muted-foreground">
            <time dateTime={detail.created_at}>{formatDateTime(detail.created_at)}</time>
          </p>
        </li>
        {detail.actions.map((a, i) => (
          <li key={`${a.created_at ?? ""}-${i}`} className={ITEM}>
            <span aria-hidden className={cn(DOT_BASE, DOT[a.action])} />
            <p className="text-sm break-words">
              <span className="font-medium" title={a.actor_id}>
                {personLabel(a.actor_id, me, emails)}
              </span>
              {a.actor_role === "admin" && a.actor_id !== me ? <span className="text-muted-foreground"> (admin)</span> : null}{" "}
              {VERB[a.action]}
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
              <p className="mt-2 rounded-md border bg-muted/50 px-3 py-2 text-sm break-words whitespace-pre-line">{a.note}</p>
            ) : null}
          </li>
        ))}
      </ol>
      <div className="border-t px-4 py-4 sm:px-5">
        <CommentBox caseId={detail.id} />
      </div>
    </Panel>
  );
}
