"use server";

import { revalidatePath } from "next/cache";

import { ApiError, actOnCase } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";
import { CASE_ACTIONS, type CaseAction } from "@/lib/types";

export interface CaseActionState {
  ok?: boolean;
  action?: CaseAction;
  error?: string;
}

/**
 * One server action for every case action (assign / note / escalate / approve /
 * decline). The API enforces the state machine and tenant scoping; a 409 comes back as
 * a readable message for the UI.
 */
export async function submitCaseAction(
  caseId: string,
  _prev: CaseActionState,
  formData: FormData,
): Promise<CaseActionState> {
  await requireAnalyst();
  const action = String(formData.get("action") ?? "") as CaseAction;
  if (!CASE_ACTIONS.includes(action)) return { error: "Unknown action." };
  const note = String(formData.get("note") ?? "").trim() || undefined;
  if (action === "note" && !note) return { action, error: "Write a note first." };
  if (note && note.length > 2000) return { action, error: "Notes are limited to 2,000 characters." };

  try {
    await actOnCase(caseId, { action, note });
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.status === 409) {
        return { action, error: err.problem.detail ?? "This action isn't allowed in the case's current state." };
      }
      if (err.status === 404) return { action, error: "This case no longer exists or isn't in your tenant." };
      return { action, error: err.message };
    }
    throw err;
  }
  revalidatePath(`/cases/${caseId}`);
  revalidatePath("/cases");
  return { ok: true, action };
}
