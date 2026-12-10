"use client";

import { useActionState, useId, useState } from "react";
import { CircleAlert } from "lucide-react";

import { submitCaseAction, type CaseActionState } from "@/app/cases/[id]/actions";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

const LIMIT = 2000;

/** Adds a note to the case (always allowed, closed cases included). */
export function CommentBox({ caseId }: { caseId: string }) {
  const id = useId();
  const [text, setText] = useState("");
  const [state, formAction, pending] = useActionState(async (prev: CaseActionState, data: FormData) => {
    const result = await submitCaseAction(caseId, prev, data);
    if (result.ok) setText("");
    return result;
  }, {});
  const tooLong = text.length > LIMIT;

  return (
    <form action={formAction} className="space-y-2" aria-busy={pending}>
      <input type="hidden" name="action" value="note" />
      <div className="flex items-baseline justify-between gap-3">
        <Label htmlFor={id}>Add comment</Label>
        <span className={cn("text-xs tabular", tooLong ? "text-decline" : "text-muted-foreground")} aria-live="polite">
          {text.length > LIMIT * 0.8 ? `${text.length} / ${LIMIT}` : null}
        </span>
      </div>
      <Textarea
        id={id}
        name="note"
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={3}
        placeholder="What you checked, and why…"
        autoComplete="off"
        aria-invalid={tooLong || undefined}
        className="min-h-20 resize-y bg-background text-sm"
      />
      <div className="flex items-center justify-between gap-3">
        <p aria-live="polite" className="min-w-0 text-xs">
          {pending ? (
            <span className="text-muted-foreground">Saving…</span>
          ) : state.error ? (
            <span role="alert" className="inline-flex items-start gap-1.5 text-decline">
              <CircleAlert aria-hidden className="mt-px size-3.5 shrink-0" />
              {state.error}
            </span>
          ) : state.ok ? (
            <span className="text-approve">Comment added.</span>
          ) : (
            <span className="text-muted-foreground">Saved to the case history for everyone.</span>
          )}
        </p>
        <Button type="submit" variant="outline" disabled={pending || !text.trim() || tooLong} className="h-10 shrink-0 px-3 sm:h-9">
          Add comment
        </Button>
      </div>
    </form>
  );
}
