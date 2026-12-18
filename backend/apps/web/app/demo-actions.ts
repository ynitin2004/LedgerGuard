"use server";

import { ApiError, getDemoStatus, sendDemoAttack, startDemo, stopDemo } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";
import { DEMO_ATTACK_KINDS, type DemoAttackKind, type DemoStatus } from "@/lib/types";

/**
 * Server actions behind the demo-traffic panel (ADR-055). The browser never calls the API:
 * each action verifies the session, then forwards the user's token from the server. Errors
 * come back as values so the panel can show them in place.
 */
export type DemoResult =
  | { ok: true; status: DemoStatus }
  /** The user has no demo merchant (404): render nothing. */
  | { ok: false; reason: "none" }
  | { ok: false; reason: "cooldown"; retryAfter: number }
  | { ok: false; reason: "offline" }
  | { ok: false; reason: "error"; message: string };

async function run(call: () => Promise<DemoStatus | null>): Promise<DemoResult> {
  const analyst = await requireAnalyst();
  if (!analyst.role) return { ok: false, reason: "none" };
  try {
    const status = await call();
    return status ? { ok: true, status } : { ok: false, reason: "none" };
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    if (err.status === 404) return { ok: false, reason: "none" };
    if (err.status === 409) return { ok: false, reason: "cooldown", retryAfter: err.retryAfter ?? 20 };
    if (err.problem.type?.endsWith(":demo-offline")) return { ok: false, reason: "offline" };
    return { ok: false, reason: "error", message: err.message };
  }
}

export async function demoStatusAction(): Promise<DemoResult> {
  return run(getDemoStatus);
}

export async function startDemoAction(): Promise<DemoResult> {
  return run(() => startDemo(15));
}

export async function stopDemoAction(): Promise<DemoResult> {
  return run(stopDemo);
}

export async function demoAttackAction(kind: DemoAttackKind): Promise<DemoResult> {
  // Server actions are public endpoints: validate the argument, not just its type.
  if (!(DEMO_ATTACK_KINDS as readonly string[]).includes(kind)) {
    return { ok: false, reason: "error", message: "Unknown attack" };
  }
  return run(() => sendDemoAttack(kind));
}
