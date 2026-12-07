"use client";

import { startTransition, useActionState, useId, useRef, useState, type ReactNode } from "react";
import { Check, CircleAlert, CircleCheck, Lock } from "lucide-react";

import { submitCaseAction, type CaseActionState } from "@/app/cases/[id]/actions";
import { DecisionBadge, StatusBadge } from "@/components/case-badges";
import { Panel, PanelHeader } from "@/components/panel";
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
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { DECISION_LABEL, shortId } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CaseAction, CaseStatus, Decision } from "@/lib/types";

const NOTE_LIMIT = 2000;

const DONE: Record<CaseAction, string> = {
  assign: "Assigned to you.",
  note: "Note added.",
  escalate: "Case escalated.",
  approve: "Payment approved. The case is closed.",
  decline: "Payment declined. The case is closed.",
};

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

/** Buttons in this panel share one height: 40px on touch screens, 36px from sm up. */
const CONTROL = "h-10 sm:h-9";
/** Inline row actions share one width, so their edges line up. */
const ROW_ACTION = "h-10 min-w-[7.5rem] sm:h-8";

function OverrideButton({
  kind,
  disabled,
  current,
  onConfirm,
}: {
  kind: "approve" | "decline";
  disabled: boolean;
  current: Decision;
  onConfirm: () => void;
}) {
  const copy = OVERRIDE_COPY[kind];
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button
          type="button"
          disabled={disabled}
          className={cn(
            CONTROL,
            "w-full text-white",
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
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            onClick={onConfirm}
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

/** One line of workflow state: label, value, and the control that changes it (if any). */
function StateRow({ label, value, action }: { label: string; value: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex min-h-14 items-center gap-3 px-4 py-2 sm:px-5">
      <dt className="w-16 shrink-0 text-sm text-muted-foreground">{label}</dt>
      <dd className="flex min-w-0 flex-1 items-center gap-3">
        <span className="min-w-0 flex-1 truncate text-sm">{value}</span>
        {action}
      </dd>
    </div>
  );
}

/**
 * Case actions, top to bottom in the order an analyst works: take ownership, write down
 * what was checked, then decide. One form; each button submits its own `action` value.
 * The API owns the state machine: this panel only hides what is clearly impossible
 * (closed cases take notes only; a case is escalated once) and shows the API's message
 * for the rest.
 */
export function ActionPanel({
  caseId,
  status,
  assignedTo,
  me,
  currentDecision,
}: {
  caseId: string;
  status: CaseStatus;
  assignedTo: string | null;
  me: string;
  currentDecision: Decision;
}) {
  const formId = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const noteId = useId();
  const noteHintId = useId();
  const [note, setNote] = useState("");
  const [state, formAction, pending] = useActionState(
    async (prev: CaseActionState, formData: FormData) => {
      const result = await submitCaseAction(caseId, prev, formData);
      if (result.ok) setNote("");
      return result;
    },
    {},
  );

  const closed = status === "closed";
  const assignedToMe = assignedTo === me;

  // Overrides are confirmed in a dialog that lives in a portal, outside the form. Build the
  // form data here (the note goes with it) and dispatch the same action.
  const confirmOverride = (kind: "approve" | "decline") => {
    const form = formRef.current;
    if (!form) return;
    const data = new FormData(form);
    data.set("action", kind);
    startTransition(() => formAction(data));
  };
  const tooLong = note.length > NOTE_LIMIT;

  return (
    <Panel aria-labelledby="actions-title">
      <PanelHeader id="actions-title" title="Actions" />

      <form ref={formRef} id={formId} action={formAction} aria-busy={pending}>
        <dl className="divide-y border-b">
          <StateRow
            label="Assignee"
            value={
              assignedTo === null ? (
                <span className="text-muted-foreground">Unassigned</span>
              ) : assignedToMe ? (
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <Check aria-hidden className="size-4 text-approve" />
                  You
                </span>
              ) : (
                <span translate="no" className="font-mono text-[0.8125rem]" title={assignedTo}>
                  {shortId(assignedTo)}
                </span>
              )
            }
            action={
              !closed && !assignedToMe ? (
                <Button
                  type="submit"
                  name="action"
                  value="assign"
                  variant="outline"
                  disabled={pending}
                  className={ROW_ACTION}
                >
                  Assign to me
                </Button>
              ) : null
            }
          />
          <StateRow
            label="Status"
            value={<StatusBadge status={status} />}
            action={
              !closed && status !== "escalated" ? (
                <Button
                  type="submit"
                  name="action"
                  value="escalate"
                  variant="outline"
                  disabled={pending}
                  className={ROW_ACTION}
                >
                  Escalate
                </Button>
              ) : null
            }
          />
        </dl>

        <div className="space-y-2 px-4 py-4 sm:px-5">
          <div className="flex items-baseline justify-between gap-3">
            <Label htmlFor={noteId}>Note</Label>
            <span
              className={cn("text-xs tabular", tooLong ? "text-decline" : "text-muted-foreground")}
              aria-live="polite"
            >
              {note.length > NOTE_LIMIT * 0.8 ? `${note.length} / ${NOTE_LIMIT}` : null}
            </span>
          </div>
          <Textarea
            id={noteId}
            name="note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={3}
            placeholder="What you checked, and why…"
            autoComplete="off"
            aria-invalid={tooLong || undefined}
            aria-describedby={state.error ? `${noteHintId} ${formId}-msg` : noteHintId}
            className="min-h-20 resize-y bg-surface text-sm"
          />
          <div className="flex items-center justify-between gap-3">
            <p id={noteHintId} className="text-xs text-muted-foreground">
              {closed ? "Notes stay on the case history." : "Also saved with an approve or decline."}
            </p>
            <Button
              type="submit"
              name="action"
              value="note"
              variant="outline"
              disabled={pending || !note.trim() || tooLong}
              className={cn(CONTROL, "shrink-0 px-3")}
            >
              Add note
            </Button>
          </div>
        </div>

        {closed ? (
          <div className="flex items-start gap-3 border-t bg-muted/40 px-4 py-4 sm:px-5">
            <Lock aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div className="min-w-0 space-y-1.5">
              <p className="text-sm font-medium">Case closed</p>
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
                Final decision
                <DecisionBadge decision={currentDecision} />
              </p>
            </div>
          </div>
        ) : (
          <div className="space-y-3 border-t px-4 py-4 sm:px-5">
            <div className="space-y-0.5">
              <h3 className="text-sm font-medium">Override the decision</h3>
              <p className="text-xs text-muted-foreground">
                Currently {DECISION_LABEL[currentDecision].toLowerCase()}. Either choice closes the case.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <OverrideButton
                kind="approve"
                disabled={pending || tooLong}
                current={currentDecision}
                onConfirm={() => confirmOverride("approve")}
              />
              <OverrideButton
                kind="decline"
                disabled={pending || tooLong}
                current={currentDecision}
                onConfirm={() => confirmOverride("decline")}
              />
            </div>
          </div>
        )}

        <div id={`${formId}-msg`} aria-live="polite" className="text-sm">
          {pending ? (
            <p className="border-t px-4 py-3 text-muted-foreground sm:px-5">Saving…</p>
          ) : state.error ? (
            <p role="alert" className="flex items-start gap-2 border-t bg-decline-soft/60 px-4 py-3 text-decline sm:px-5">
              <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
              {state.error}
            </p>
          ) : state.ok && state.action ? (
            <p className="flex items-start gap-2 border-t bg-approve-soft/60 px-4 py-3 text-approve sm:px-5">
              <CircleCheck aria-hidden className="mt-0.5 size-4 shrink-0" />
              {DONE[state.action]}
            </p>
          ) : null}
        </div>
      </form>
    </Panel>
  );
}
