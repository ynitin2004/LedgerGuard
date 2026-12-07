import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

/**
 * M9 acceptance: the analyst end-to-end flow, recorded as video (playwright.config.ts).
 * Real stack: the Next.js server → LedgerGuard API (JWKS-verified Supabase tokens) → Postgres.
 * Logins come from backend/scripts/seed_dashboard_users.py.
 */
interface Login {
  email: string;
  password: string;
  role: string;
  tenant_id?: string;
}

const users: Login[] = JSON.parse(
  readFileSync(path.join(__dirname, ".users.json"), "utf-8"),
) as Login[];
const analystA = users.find((u) => u.email.startsWith("analyst-a"))!;
const analystB = users.find((u) => u.email.startsWith("analyst-b"))!;

async function signIn(page: Page, login: Login) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(login.email);
  await page.getByLabel("Password").fill(login.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  // Post-login landing is the overview; the flow then opens the queue explicitly.
  await expect(page).toHaveURL(/\/overview/);
}

/** The first case in the queue that is still open for decisions. */
async function openActionableCase(page: Page): Promise<string> {
  await page.goto("/cases");
  const links = page.getByRole("link", { name: /open case/i });
  await expect(links.first()).toBeVisible();
  const hrefs = await links.evaluateAll((els) => els.map((e) => e.getAttribute("href")!));
  for (const href of hrefs) {
    await page.goto(href);
    await expect(page.getByRole("heading", { name: "Actions" })).toBeVisible();
    // Closed cases show a "Case closed" state instead of the override buttons.
    const approve = page.getByRole("button", { name: "Approve" });
    if ((await approve.count()) > 0 && (await approve.isEnabled())) return href;
  }
  throw new Error("no case in the queue can still be approved: run scripts/demo_payments.py");
}

let workedCase = "";

test("signed-out visitors are sent to the login page", async ({ page }) => {
  await page.goto("/cases");
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Email").fill(analystA.email);
  await page.getByLabel("Password").fill("wrong-password-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  // Next.js also renders an (empty) route-announcer alert, so match by text.
  await expect(page.getByRole("alert").filter({ hasText: /incorrect/i })).toBeVisible();
});

test("analyst A triages a case: assign, note, approve; a stale second approve gets a 409", async ({
  page,
  context,
}) => {
  await signIn(page, analystA);
  workedCase = await openActionableCase(page);

  // A second tab on the same case, loaded before the case is closed.
  const stale = await context.newPage();
  await stale.goto(workedCase);
  await expect(stale.getByRole("button", { name: "Approve" })).toBeEnabled();

  await page.getByRole("button", { name: "Assign to me" }).click();
  await expect(page.getByText("Assigned to you.")).toBeVisible();

  await page.getByLabel("Note").fill("Velocity burst from a new customer; amount far above history.");
  await page.getByRole("button", { name: "Add note" }).click();
  await expect(page.getByText("Note added.")).toBeVisible();

  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: /confirm/i }).click();
  await expect(page.getByText("Payment approved. The case is closed.")).toBeVisible();
  await expect(page.getByText("Closed").first()).toBeVisible();
  // A closed case reads as a state: the override buttons give way to "Case closed".
  await expect(page.getByText("Case closed")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);

  // The stale tab still shows Approve; the API refuses the second override (409).
  await stale.getByRole("button", { name: "Approve" }).click();
  await stale.getByRole("alertdialog").getByRole("button", { name: /confirm/i }).click();
  await expect(stale.getByRole("alert").filter({ hasText: /closed|not allowed/i })).toBeVisible();
  await stale.close();

  // Signing out ends the session: protected pages redirect to login again.
  await page.getByRole("button", { name: /account/i }).click();
  await page.getByRole("menuitem", { name: /sign out/i }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/cases");
  await expect(page).toHaveURL(/\/login/);
});

test("analyst B (another tenant) cannot see analyst A's case", async ({ page }) => {
  test.skip(!workedCase, "needs the case from the previous test");
  await signIn(page, analystB);
  // The API answers 404 for another tenant's case. The page streams (loading.tsx), so
  // Next.js keeps HTTP 200 and renders the not-found UI (documented in
  // node_modules/next/dist/docs/.../not-found.md). What matters: none of A's data shows.
  await page.goto(workedCase);
  await expect(page.getByRole("heading", { name: "Case not found" })).toBeVisible();
  const caseId = workedCase.split("/").pop()!;
  await expect(page.getByText(caseId)).toHaveCount(0);
  await expect(page.getByText(/AI summary|Evidence/)).toHaveCount(0);
  await page.goto("/cases");
  await expect(page.locator(`a[href="${workedCase}"]`)).toHaveCount(0);
});
