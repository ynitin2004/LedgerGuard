import { DemoPanel } from "@/components/demo/demo-panel";
import { ApiError, getDemoStatus } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";

/**
 * The demo-traffic switch (ADR-055), only for users with a demo merchant. The API answers
 * 404 for everyone else, and then nothing renders: no panel, no error. Any other failure
 * also renders nothing, so the demo never gets in the way of the Overview.
 */
export async function DemoSection() {
  const analyst = await requireAnalyst();
  if (!analyst.role) return null;
  let status;
  try {
    status = await getDemoStatus();
  } catch (err) {
    if (err instanceof ApiError) return null;
    throw err;
  }
  return status ? <DemoPanel initial={status} /> : null;
}
