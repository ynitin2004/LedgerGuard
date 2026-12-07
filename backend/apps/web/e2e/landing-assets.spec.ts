import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

/**
 * Product imagery for the public landing page: real console screens at 2x, captured from the
 * running stack with analyst A's seeded data. Not part of the acceptance run:
 *   LANDING_ASSETS=1 npx playwright test landing-assets
 * File names are new whenever the content changes (next/image caches by URL in dev).
 * Send fresh traffic first (scripts/demo_payments.py) so the latency strip has data.
 */
test.skip(!process.env.LANDING_ASSETS, "set LANDING_ASSETS=1 to recapture the landing imagery");
test.use({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, video: "off" });

interface Login {
  email: string;
  password: string;
}
const users = JSON.parse(readFileSync(path.join(__dirname, ".users.json"), "utf-8")) as Login[];
const analystA = users.find((u) => u.email.startsWith("analyst-a"))!;
const OUT = path.join(__dirname, "..", "public", "landing");

async function settle(page: Page) {
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  await page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
  await page.waitForTimeout(400);
}

/** A console panel, found by its heading. */
function panel(page: Page, name: string) {
  return page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name, exact: true }) })
    .first();
}

test("landing imagery", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/login");
  await page.getByLabel("Email").fill(analystA.email);
  await page.getByLabel("Password").fill(analystA.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/overview/);

  await settle(page);
  await page.screenshot({ path: path.join(OUT, "console-overview.png") });
  const health = panel(page, "System health");
  await health.screenshot({ path: path.join(OUT, "crop-health.png") });
  // The hot-path latency cell alone (p50 / p93 / p97 / p99), for a close-up.
  await health
    .locator("div")
    .filter({ hasText: "Hot-path latency" })
    .filter({ hasText: "p99 target" })
    .last()
    .screenshot({ path: path.join(OUT, "crop-latency.png") });

  await page.goto("/rules");
  await settle(page);
  await page.screenshot({ path: path.join(OUT, "console-rules.png") });
  await panel(page, "From score to decision").screenshot({ path: path.join(OUT, "crop-thresholds.png") });

  await page.goto("/cases?status=summarized");
  await settle(page);
  await page.screenshot({ path: path.join(OUT, "console-queue.png") });

  // A case whose summary cites more than one rule.
  await page.locator("tr").filter({ hasText: "VELOCITY_5M" }).first().getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Actions" })).toBeVisible();
  await settle(page);
  await page.screenshot({ path: path.join(OUT, "console-case.png") });
  await panel(page, "AI summary").screenshot({ path: path.join(OUT, "crop-summary.png") });
  await panel(page, "Actions").screenshot({ path: path.join(OUT, "crop-actions.png") });
});
