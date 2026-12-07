import "server-only";

import { io } from "next/cache";
import { redirect } from "next/navigation";
import { cache } from "react";

import { createClient } from "@/lib/supabase/server";

export type Role = "analyst" | "admin";

export interface Analyst {
  userId: string;
  email: string | null;
  role: Role | null; // null: signed in, but no dashboard role in app_metadata
  tenantId: string | null;
}

/**
 * The verified user for this request, or null. getClaims() verifies the access token's
 * signature against the project's JWKS; role and tenant come only from app_metadata,
 * which only a Supabase admin can set (ADR-038). Deduplicated per render with cache().
 */
export const getAnalyst = cache(async (): Promise<Analyst | null> => {
  // getClaims() checks expiry against the clock: request-time only. With Cache
  // Components this keeps the session check out of the prerendered shell (next/cache io).
  await io();
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims) return null;
  const claims = data.claims;
  const meta = (claims.app_metadata ?? {}) as Record<string, unknown>;
  const role = meta.role === "analyst" || meta.role === "admin" ? meta.role : null;
  const tenantId = typeof meta.tenant_id === "string" ? meta.tenant_id : null;
  return {
    userId: claims.sub,
    email: typeof claims.email === "string" ? claims.email : null,
    role,
    tenantId,
  };
});

/** For pages and actions: the signed-in analyst, or a redirect to /login. */
export async function requireAnalyst(): Promise<Analyst> {
  const analyst = await getAnalyst();
  if (!analyst) redirect("/login");
  return analyst;
}

/**
 * The raw access token to forward to the LedgerGuard API. Only called after
 * getAnalyst() verified the session; the API verifies the token again itself.
 */
export async function getAccessToken(): Promise<string | null> {
  const supabase = await createClient();
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}
