"use client";

import { startTransition, useActionState, useId, useRef, useState } from "react";
import { CircleAlert, CircleCheck } from "lucide-react";

import { submitCaseAction, type CaseActionState } from "@/app/cases/[id]/actions";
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
import { DECISION_LABEL } from "@/lib/format";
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
          variant="outline"
          disabled={disabled}
          className={cn(
            "h-10 sm:h-8",
            kind === "approve"
              ? "text-approve hover:bg-approve-soft hover:text-approve"
              : "text-decline hover:bg-decline-soft hover:text-decline",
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
                ? "bg-approve! text-white hover:bg-approve/90!"
                : "bg-decline! text-white hover:bg-decline/90!"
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
 * Case actions. One form; each button submits its own `action` value. The API owns the
 * state machine, so this panel only pre-disables what is clearly impossible (closed cases
 * take notes only; a case is escalated once) and shows the API's message for the rest.
 */
export function ActionPanel({
  caseId,
  status,
  assignedToMe,
  currentDecision,
}: {
  caseId: string;
  status: CaseStatus;
  assignedToMe: boolean;
  currentDecision: Decision;
}) {
  const formId = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const noteId = useId();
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
    <section aria-labelledby="actions-title" className="rounded-lg border bg-surface">
      <div className="flex items-baseline justify-between gap-3 border-b px-4 py-3">
        <h2 id="actions-title" className="text-base font-semibold">
          Actions
        </h2>
        {closed ? <p className="text-xs text-muted-foreground">Closed: notes only</p> : null}
      </div>

      <form ref={formRef} id={formId} action={formAction} className="space-y-3 px-4 py-4" aria-busy={pending}>
        <div className="space-y-1.5">
          <div className="flex items-baseline justify-between">
            <Label htmlFor={noteId}>Note</Label>
            <span className={cn("text-xs tabular", tooLong ? "text-decline" : "text-muted-foreground")} aria-live="polite">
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
            aria-describedby={state.error ? `${formId}-msg` : undefined}
            className="min-h-20 resize-y bg-surface text-sm"
          />
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Button
            type="submit"
            name="action"
            value="note"
            disabled={pending || !note.trim() || tooLong}
            className="h-10 sm:h-8"
          >
            Add note
          </Button>
          <Button
            type="submit"
            name="action"
            value="assign"
            variant="outline"
            disabled={pending || closed || assignedToMe}
            className="h-10 sm:h-8"
          >
            {assignedToMe ? "Assigned to you" : "Assign to me"}
          </Button>
          <Button
            type="submit"
            name="action"
            value="escalate"
            variant="outline"
            disabled={pending || closed || status === "escalated"}
            className="col-span-2 h-10 sm:h-8"
          >
            {status === "escalated" ? "Escalated" : "Escalate"}
          </Button>
        </div>

        <div className="space-y-2 border-t pt-3">
          <p className="text-xs text-muted-foreground">Override the decision. Closes the case.</p>
          <div className="grid grid-cols-2 gap-2">
            <OverrideButton
              kind="approve"
              disabled={pending || closed || tooLong}
              current={currentDecision}
              onConfirm={() => confirmOverride("approve")}
            />
            <OverrideButton
              kind="decline"
              disabled={pending || closed || tooLong}
              current={currentDecision}
              onConfirm={() => confirmOverride("decline")}
            />
          </div>
        </div>

        <div id={`${formId}-msg`} aria-live="polite" className="min-h-5 text-sm">
          {pending ? (
            <p className="text-muted-foreground">Saving…</p>
          ) : state.error ? (
            <p role="alert" className="flex items-start gap-1.5 text-decline">
              <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
              {state.error}
            </p>
          ) : state.ok && state.action ? (
            <p className="flex items-start gap-1.5 text-approve">
              <CircleCheck aria-hidden className="mt-0.5 size-4 shrink-0" />
              {DONE[state.action]}
            </p>
          ) : null}
        </div>
      </form>
    </section>
  );
}
