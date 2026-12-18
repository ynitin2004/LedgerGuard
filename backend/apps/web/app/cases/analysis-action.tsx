"use server";

import type { ReactNode } from "react";

import { CaseAnalysis } from "@/app/cases/case-analysis";
import { ApiError, getAnalysts, getRiskConfig } from "@/lib/api";
import { emailMap } from "@/lib/format";
import { requireAnalyst } from "@/lib/session";
import type { AnalystEntry } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function optional<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch (err) {
    if (err instanceof ApiError) return fallback;
    throw err;
  }
}

/**
 * The analysis panel beside the queue, rendered on the server only when the browser asks
 * for it: the panel exists from xl up, so phones and tablets never fetch the case for it.
 * The API still scopes the case to the caller's tenant (404 otherwise).
 */
export async function loadAnalysisAction(caseId: string): Promise<ReactNode> {
  const analyst = await requireAnalyst();
  if (!analyst.role || !UUID.test(caseId)) return null;
  const [config, analysts] = await Promise.all([
    optional(getRiskConfig, null),
    optional(getAnalysts, [] as AnalystEntry[]),
  ]);
  return (
    <CaseAnalysis
      caseId={caseId}
      thresholds={config?.thresholds ?? null}
      rules={Object.fromEntries((config?.rules.rules ?? []).map((r) => [r.code, r.description]))}
      me={analyst.userId}
      emails={emailMap(analysts)}
      now={Date.now()}
    />
  );
}
