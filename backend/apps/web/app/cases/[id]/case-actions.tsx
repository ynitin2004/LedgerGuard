"use client";

import { startTransition, useActionState, useId, useState } from "react";
import { Check, ChevronDown, CircleAlert, CircleCheck, Info, Lock, UserRound } from "lucide-react";

import { submitCaseAction, type CaseActionState } from "@/app/cases/[id]/actions";
import { DecisionBadge } from "@/components/case-badges";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { canAssign, canClose, canEscalate, type Viewer } from "@/lib/case-state";
import { DECISION_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CaseAction, CaseStatus, Decision } from "@/lib/types";

const NOTE_LIMIT = 2000;

const OVERRIDE_COPY: Record<"approve" | "decline", { title: string; verb: string; body: string }> = {
  approve: {
    title: "Approve this payment?",
    verb: "Confirm approval",
    body: "This overrides the engine and closes the case. The merchant is notified by webhook. The original decision stays on record.",
  },
  decline: {
    title: "Decline this payment?",
    verb: "Confirm decline",
    body: "This records an analyst decline and closes the case. The merchant is notified by webhook. The original decision stays on record.",
  },
};

function doneMessage(state: CaseActionState): string {
  switch (state.action) {
    case "assign":
      return state.assigneeLabel ? `Assigned to ${state.assigneeLabel}.` : "Assigned to you.";
    case "note":
      return "Comment added.";
    case "escalate":
      return "Case escalated. It stays unassigned until an admin assigns it.";
    case "approve":
      return "Payment approved. The case is closed.";
    case "decline":
      return "Payment declined. The case is closed.";
    default:
      return "Saved.";
  }
}

export interface AssigneeOption {
  userId: string;
  label: string;
}

/** Approve or decline: a confirm dialog with an optional reason saved with the override. */
function OverrideDialog({
  kind,
  current,
  disabled,
  onConfirm,
}: {
  kind: "approve" | "decline";
  current: Decision;
  disabled: boolean;
  onConfirm: (note: string) => void;
}) {
  const copy = OVERRIDE_COPY[kind];
  const [note, setNote] = useState("");
  const noteId = useId();
  const tooLong = note.length > NOTE_LIMIT;
  return (
    <AlertDialog onOpenChange={(open) => (open ? null : setNote(""))}>
      <AlertDialogTrigger asChild>
        <Button
          type="button"
          disabled={disabled}
          className={cn(
            "h-10 text-white sm:h-9",
            kind === "approve" ? "bg-approve-solid hover:bg-approve-solid/90" : "bg-decline-solid hover:bg-decline-solid/90",
          )}
        >
          {kind === "approve" ? "Approve" : "Decline"}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{copy.title}</AlertDialogTitle>
          <AlertDialogDescription>
            {copy.body} The current decision is{" "}
            <strong className="font-medium text-foreground">{DECISION_LABEL[current]}</strong>.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="space-y-1.5">
          <Label htmlFor={noteId}>Reason (optional, added to the activity)</Label>
          <Textarea
            id={noteId}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={3}
            placeholder="What you checked, and why…"
            aria-invalid={tooLong || undefined}
            className="min-h-20 resize-y bg-surface text-sm"
          />
          {tooLong ? <p className="text-xs text-decline">Limited to 2,000 characters.</p> : null}
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={tooLong}
            onClick={() => onConfirm(note)}
            // Slot concatenates (doesn't merge) classes, so the default bg-primary must be overridden.
            className={
              kind === "approve"
                ? "bg-approve-solid! text-white hover:bg-approve-solid/90!"
                : "bg-decline-solid! text-white hover:bg-decline-solid/90!"
            }
          >
            {copy.verb}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * The case header's actions, in the order an analyst works: own it, escalate if needed,
 * then decide. The API owns the rules; this mirrors them (lib/case-state.ts) to disable a
 * control with its reason written underneath, and still shows the API's answer if it refuses.
 */
export function CaseActions({
  caseId,
  status,
  assignedTo,
  assignedLabel,
  viewer,
  currentDecision,
  assignees,
}: {
  caseId: string;
  status: CaseStatus;
  assignedTo: string | null;
  assignedLabel: string | null;
  viewer: Viewer;
  currentDecision: Decision;
  /** Analysts of the case's tenant, the viewer excluded ("Assign to me" covers them). */
  assignees: AssigneeOption[];
}) {
  const [state, dispatch, pending] = useActionState(
    (prev: CaseActionState, data: FormData) => submitCaseAction(caseId, prev, data),
    {},
  );
  const msgId = useId();
  const facts = { status, assigned_to: assignedTo };
  const assign = canAssign(facts, viewer);
  const escalate = canEscalate(facts);
  const close = canClose(facts, viewer);

  const send = (action: CaseAction, extra: Record<string, string> = {}) => {
    const data = new FormData();
    data.set("action", action);
    for (const [k, v] of Object.entries(extra)) data.set(k, v);
    startTransition(() => dispatch(data));
  };

  // One explanation per distinct reason, written out under the buttons (not only on hover).
  const reasons = [...new Set([assign, close].flatMap((p) => (p.ok ? [] : [p.reason])))];
  const closed = status === "closed";

  return (
    <div className="space-y-2" aria-describedby={msgId}>
      {!closed ? (
        <div className="grid grid-cols-3 gap-2 sm:flex sm:flex-wrap sm:items-center sm:justify-end">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                variant="outline"
                disabled={pending || !assign.ok}
                className="col-span-3 h-10 justify-between gap-2 sm:col-span-1 sm:h-9 sm:max-w-64"
                aria-label={`Assignee: ${assignedLabel ?? "unassigned"}. Change assignee`}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <UserRound aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                  <span className="truncate">{assignedTo ? "Reassign" : "Assign"}</span>
                </span>
                <ChevronDown aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
              {assignedTo !== viewer.userId ? (
                <DropdownMenuItem onSelect={() => send("assign")}>Assign to me</DropdownMenuItem>
              ) : null}
              {assignees.length ? (
                <>
                  {assignedTo !== viewer.userId ? <DropdownMenuSeparator /> : null}
                  <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
                    Analysts in this tenant
                  </DropdownMenuLabel>
                  {assignees.map((a) => (
                    <DropdownMenuItem
                      key={a.userId}
                      disabled={a.userId === assignedTo}
                      onSelect={() => send("assign", { assignee: a.userId, assignee_label: a.label })}
                    >
                      <span className="min-w-0 flex-1 truncate">{a.label}</span>
                      {a.userId === assignedTo ? <Check aria-hidden className="size-4" /> : null}
                    </DropdownMenuItem>
                  ))}
                </>
              ) : (
                <p className="px-2 py-1.5 text-xs text-muted-foreground">
                  Other analysts appear here after their first sign-in.
                </p>
              )}
            </DropdownMenuContent>
          </DropdownMenu>

          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button
                type="button"
                variant="outline"
                disabled={pending || !escalate.ok}
                className="h-10 sm:h-9"
                title={escalate.ok ? undefined : escalate.reason}
              >
                Escalate
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Escalate this case?</AlertDialogTitle>
                <AlertDialogDescription>
                  Escalating clears the assignee. An admin then assigns the case, and only that assignee or an admin
                  can approve or decline it.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction onClick={() => send("escalate")}>Escalate</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>

          <OverrideDialog
            kind="decline"
            current={currentDecision}
            disabled={pending || !close.ok}
            onConfirm={(note) => send("decline", note.trim() ? { note } : {})}
          />
          <OverrideDialog
            kind="approve"
            current={currentDecision}
            disabled={pending || !close.ok}
            onConfirm={(note) => send("approve", note.trim() ? { note } : {})}
          />
        </div>
      ) : null}

      {closed ? (
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground sm:justify-end">
          <Lock aria-hidden className="size-4" />
          <span className="font-medium text-foreground">Case closed</span>
          with final decision
          <DecisionBadge decision={currentDecision} />
          <span className="basis-full sm:text-right">Comments can still be added.</span>
        </p>
      ) : null}

      {!closed && reasons.length ? (
        <ul className="space-y-1 sm:text-right">
          {reasons.map((r) => (
            <li key={r} className="flex items-start gap-1.5 text-xs text-muted-foreground sm:justify-end">
              <Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />
              {r}
            </li>
          ))}
        </ul>
      ) : null}

      <div id={msgId} aria-live="polite" className="text-sm sm:text-right">
        {pending ? (
          <p className="text-muted-foreground">Saving…</p>
        ) : state.error && state.action !== "note" ? (
          <p role="alert" className="inline-flex items-start gap-2 rounded-md bg-decline-soft/70 px-3 py-2 text-left text-decline">
            <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
            {state.error}
          </p>
        ) : state.ok && state.action && state.action !== "note" ? (
          <p className="inline-flex items-start gap-2 rounded-md bg-approve-soft/70 px-3 py-2 text-left text-approve">
            <CircleCheck aria-hidden className="mt-0.5 size-4 shrink-0" />
            {doneMessage(state)}
          </p>
        ) : null}
      </div>
    </div>
  );
}
