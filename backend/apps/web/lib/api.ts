import "server-only";

import { cache } from "react";

import { getAccessToken } from "@/lib/session";
import type {
  AnalystEntry,
  CaseAction,
  CaseDetail,
  CasePage,
  CaseStatus,
  Decision,
  DemoAttackKind,
  DemoStatus,
  ModelsOverview,
  Overview,
  Problem,
  RelatedGraph,
  RiskConfig,
} from "@/lib/types";

/**
 * Server-only client for the LedgerGuard analyst API. The browser never calls the API:
 * the Next.js server forwards the signed-in user's Supabase access token as a Bearer
 * token, and the API verifies it against the project's JWKS (ADR-038, ADR-045).
 */
const API_URL = process.env.LG_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    public readonly problem: Problem,
    /** Seconds from the response's Retry-After header, when it sent one. */
    public readonly retryAfter: number | null = null,
  ) {
    super(problem.detail ?? problem.title ?? `API error ${problem.status}`);
  }
  get status(): number {
    return this.problem.status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getAccessToken();
  if (!token) throw new ApiError({ status: 401, title: "Not signed in" });
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: {
        ...init.headers,
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
      },
      cache: "no-store", // per-user, always fresh
    });
  } catch {
    throw new ApiError({ status: 503, title: "LedgerGuard API is unreachable" });
  }
  if (!res.ok) {
    const problem = (await res.json().catch(() => null)) as Problem | null;
    const retry = Number.parseInt(res.headers.get("Retry-After") ?? "", 10);
    throw new ApiError(
      problem ?? { status: res.status, title: res.statusText },
      Number.isFinite(retry) && retry >= 0 ? retry : null,
    );
  }
  return (await res.json()) as T;
}

export interface CaseQuery {
  status?: CaseStatus;
  priority?: 1 | 2;
  currentDecision?: Decision;
  cursor?: string;
  limit?: number;
}

export function listCases(query: CaseQuery = {}): Promise<CasePage> {
  const params = new URLSearchParams();
  if (query.status) params.set("status", query.status);
  if (query.priority) params.set("priority", String(query.priority));
  if (query.currentDecision) params.set("current_decision", query.currentDecision);
  if (query.cursor) params.set("cursor", query.cursor);
  params.set("limit", String(query.limit ?? 25));
  return request<CasePage>(`/v1/investigations?${params}`);
}

export function getCase(id: string): Promise<CaseDetail> {
  return request<CaseDetail>(`/v1/investigations/${encodeURIComponent(id)}`);
}

export function actOnCase(
  id: string,
  body: { action: CaseAction; note?: string; assignee?: string },
): Promise<CaseDetail> {
  return request<CaseDetail>(`/v1/investigations/${encodeURIComponent(id)}/actions`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** Decision mix, hourly series, reasons, backlog and analyst work over the last `hours` (1-168). */
export function getOverview(hours: number): Promise<Overview> {
  const h = Math.min(168, Math.max(1, Math.trunc(hours)));
  return request<Overview>(`/v1/overview?hours=${h}`);
}

/** The active rules, thresholds and model (read-only). Deduplicated per render. */
export const getRiskConfig = cache((): Promise<RiskConfig> => request<RiskConfig>("/v1/risk/config"));

/**
 * Case counts by status for the sidebar. `cases_by_status` is not windowed, so the
 * cheapest window (1 hour) is enough. Deduplicated per render.
 */
export const getCaseCounts = cache(
  async (): Promise<Overview["cases_by_status"]> => (await getOverview(1)).cases_by_status,
);

/** Analysts who can be assigned (the caller's tenant; admins get every tenant's). */
export const getAnalysts = cache(
  async (): Promise<AnalystEntry[]> => (await request<{ items: AnalystEntry[] }>("/v1/analysts")).items,
);

/** The case customer's devices and the other customers seen on them (M11). */
export function getRelated(id: string): Promise<RelatedGraph> {
  return request<RelatedGraph>(`/v1/investigations/${encodeURIComponent(id)}/related`);
}

/** Registered models with training-time metrics, and weekly metric runs for one client. */
export function getModels(clientId?: string, runs = 1): Promise<ModelsOverview> {
  const params = new URLSearchParams({ runs: String(runs) });
  if (clientId) params.set("client_id", clientId);
  return request<ModelsOverview>(`/v1/models?${params}`);
}

/** The demo merchant's status, or null when this user has none (the API answers 404). */
export async function getDemoStatus(): Promise<DemoStatus | null> {
  try {
    return await request<DemoStatus>("/v1/demo");
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

/** Turn the demo merchant's synthetic traffic on for `minutes` (1-30). */
export function startDemo(minutes: number): Promise<DemoStatus> {
  const m = Math.min(30, Math.max(1, Math.trunc(minutes)));
  return request<DemoStatus>("/v1/demo/start", { method: "POST", body: JSON.stringify({ minutes: m }) });
}

export function stopDemo(): Promise<DemoStatus> {
  return request<DemoStatus>("/v1/demo/stop", { method: "POST" });
}

/** Queue one scripted attack. 409 with Retry-After inside the cooldown, 503 when the simulator is offline. */
export function sendDemoAttack(kind: DemoAttackKind): Promise<DemoStatus> {
  return request<DemoStatus>("/v1/demo/attacks", { method: "POST", body: JSON.stringify({ kind }) });
}
