/**
 * What the signed-in user may do on a case, and how close it is to its due time. Pure, safe
 * on server and client.
 *
 * The API owns these rules (domain/cases.py `next_status` and `check_permitted`, ADR-052);
 * this mirror only exists so the console can disable a control with an explanation instead
 * of letting the user run into a 409 or 403. The API's answer still wins: server actions
 * handle both errors.
 */
import type { CaseStatus } from "@/lib/types";

export interface Viewer {
  userId: string;
  role: "analyst" | "admin" | null;
}

export interface CaseFacts {
  status: CaseStatus;
  assigned_to: string | null;
}

/** Either allowed, or not with the sentence the UI shows next to the disabled control. */
export type Permission = { ok: true } | { ok: false; reason: string };

const ALLOWED: Permission = { ok: true };
const CLOSED: Permission = { ok: false, reason: "The case is closed. Only notes can be added." };

export function canAssign(c: CaseFacts, v: Viewer): Permission {
  if (c.status === "closed") return CLOSED;
  if (c.status === "escalated" && v.role !== "admin") {
    return { ok: false, reason: "Escalated cases are assigned by an admin." };
  }
  return ALLOWED;
}

export function canEscalate(c: CaseFacts): Permission {
  if (c.status === "closed") return CLOSED;
  if (c.status === "escalated") return { ok: false, reason: "The case is already escalated." };
  return ALLOWED;
}

/** Approve or decline (both close the case). */
export function canClose(c: CaseFacts, v: Viewer): Permission {
  if (c.status === "closed") return CLOSED;
  if (c.status === "escalated" && v.role !== "admin" && c.assigned_to !== v.userId) {
    return {
      ok: false,
      reason:
        c.assigned_to === null
          ? "Unassigned: waiting for an admin to assign this escalated case. Then its assignee or an admin closes it."
          : "Only the assignee or an admin can close an escalated case.",
    };
  }
  return ALLOWED;
}

export type DueState =
  | { kind: "done" } // closed: the due time no longer applies
  | { kind: "none" } // no due time stored
  | { kind: "overdue"; ms: number }
  | { kind: "soon"; ms: number } // under an hour left
  | { kind: "ok"; ms: number };

const HOUR = 3_600_000;

export function dueState(dueAt: string | null, status: CaseStatus, now: number): DueState {
  if (status === "closed") return { kind: "done" };
  if (!dueAt) return { kind: "none" };
  const left = Date.parse(dueAt) - now;
  if (Number.isNaN(left)) return { kind: "none" };
  if (left < 0) return { kind: "overdue", ms: -left };
  return left < HOUR ? { kind: "soon", ms: left } : { kind: "ok", ms: left };
}

/** "3 h 12 min", "45 min", "4 d 2 h": the distance to or past a due time. */
export function formatSpan(ms: number): string {
  const min = Math.floor(ms / 60_000);
  if (min < 1) return "under 1 min";
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  if (h < 48) return min % 60 ? `${h} h ${min % 60} min` : `${h} h`;
  const d = Math.floor(h / 24);
  return h % 24 ? `${d} d ${h % 24} h` : `${d} d`;
}

/** Compact form for dense rows: "3h", "45m", "4d". */
export function formatSpanShort(ms: number): string {
  const min = Math.floor(ms / 60_000);
  if (min < 60) return `${Math.max(1, min)}m`;
  const h = Math.floor(min / 60);
  return h < 48 ? `${h}h` : `${Math.floor(h / 24)}d`;
}

/** Queue rows: "39m", "1h 22m", "23h 4m", "2d 18h". */
export function formatSpanCompact(ms: number): string {
  const min = Math.floor(ms / 60_000);
  if (min < 1) return "<1m";
  if (min < 60) return `${min}m`;
  const h = Math.floor(min / 60);
  if (h < 48) return min % 60 ? `${h}h ${min % 60}m` : `${h}h`;
  const d = Math.floor(h / 24);
  return h % 24 ? `${d}d ${h % 24}h` : `${d}d`;
}
