"use server";

import { revalidatePath } from "next/cache";

import { ApiError, actOnCase } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";
import { CASE_ACTIONS, type CaseAction } from "@/lib/types";

export interface CaseActionState {
  ok?: boolean;
  action?: CaseAction;
  /** The assignee chosen in the picker, when it wasn't the caller (for the message). */
  assigneeLabel?: string;
  error?: string;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * One server action for every case action (assign / note / escalate / approve / decline).
 * The API enforces the state machine (409), separation of duties on escalated cases (403,
 * ADR-052), the assignee directory (422) and tenant scoping (404); each comes back as a
 * sentence the UI can show.
 */
export async function submitCaseAction(
  caseId: string,
  _prev: CaseActionState,
  formData: FormData,
): Promise<CaseActionState> {
  const analyst = await requireAnalyst();
  if (!analyst.role) return { error: "Your account has no console role." };
  if (!UUID.test(caseId)) return { error: "This case id isn't valid." };
  const action = String(formData.get("action") ?? "") as CaseAction;
  if (!CASE_ACTIONS.includes(action)) return { error: "Unknown action." };
  const note = String(formData.get("note") ?? "").trim() || undefined;
  if (action === "note" && !note) return { action, error: "Write a comment first." };
  if (note && note.length > 2000) return { action, error: "Comments are limited to 2,000 characters." };
  const rawAssignee = String(formData.get("assignee") ?? "").trim();
  const assignee = action === "assign" && rawAssignee ? rawAssignee : undefined;
  if (assignee && !UUID.test(assignee)) return { action, error: "Pick an analyst from the list." };
  const assigneeLabel = assignee ? String(formData.get("assignee_label") ?? "").slice(0, 200) || undefined : undefined;

  try {
    await actOnCase(caseId, { action, note, assignee });
  } catch (err) {
    if (err instanceof ApiError) {
      const detail = err.problem.detail;
      if (err.status === 409) {
        return { action, error: detail ?? "This action isn't allowed in the case's current state." };
      }
      if (err.status === 403) {
        return { action, error: detail ? `Not allowed: ${detail}.` : "You're not allowed to take this action on this case." };
      }
      if (err.status === 422 && assignee) {
        return { action, error: "That analyst can't be assigned to this case. Pick another one from the list." };
      }
      if (err.status === 404) return { action, error: "This case no longer exists or isn't in your tenant." };
      return { action, error: err.message };
    }
    throw err;
  }
  revalidatePath(`/cases/${caseId}`);
  revalidatePath("/cases");
  return { ok: true, action, assigneeLabel };
}
