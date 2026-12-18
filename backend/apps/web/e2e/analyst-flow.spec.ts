import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

/**
 * M9 acceptance, updated for the M14 console: the analyst end-to-end flow, recorded as video
 * (playwright.config.ts). Real stack: the Next.js server → LedgerGuard API (JWKS-verified
 * Supabase tokens) → Postgres. Logins come from backend/scripts/seed_dashboard_users.py.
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
const admin = users.find((u) => u.role === "admin");

async function signIn(page: Page, login: Login) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(login.email);
  await page.getByLabel("Password").fill(login.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  // Post-login landing is the overview; the flow then opens the queue explicitly.
  await expect(page).toHaveURL(/\/overview/);
}

/** Case pages linked from the queue that are still open for decisions, skipping `except`. */
async function openActionableCase(page: Page, except: string[] = []): Promise<string> {
  await page.goto("/cases?tab=declined");
  const links = page.getByRole("link", { name: /open case/i });
  await expect(links.first()).toBeVisible();
  const hrefs = [
    ...new Set(await links.evaluateAll((els) => els.map((e) => e.getAttribute("href")!))),
  ].filter((h) => /^\/cases\/[0-9a-f-]{36}$/.test(h) && !except.includes(h));
  for (const href of hrefs) {
    await page.goto(href);
    await expect(page.getByRole("navigation", { name: "Case views" })).toBeVisible();
    const approve = page.getByRole("button", { name: "Approve", exact: true });
    if ((await approve.count()) > 0 && (await approve.isEnabled())) return href;
  }
  throw new Error("no case in the queue can still be approved: run scripts/demo_payments.py");
}

async function assignToMe(page: Page) {
  await page.getByRole("button", { name: /^Assignee:/ }).click();
  await page.getByRole("menuitem", { name: "Assign to me" }).click();
  await expect(page.getByText("Assigned to you.")).toBeVisible();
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

test("the queue: tabs, score and decision per row, preview panel beside it", async ({ page }) => {
  await signIn(page, analystA);
  // The sidebar counts cases by status.
  await expect(page.getByRole("region", { name: "Cases by status" }).getByText("Escalated")).toBeVisible();
  await page.goto("/cases");
  const tabs = page.getByRole("navigation", { name: "Queue" });
  // Status tabs (Escalated, Closed) carry a count after the label.
  for (const t of ["All", "Declined", "Review", "Approved after review", "Escalated", "Closed"]) {
    await expect(tabs.getByRole("link", { name: new RegExp(`^${t}\\s*[\\d,]*$`) })).toBeVisible();
  }
  // Every row shows the engine's score (3 decimals) and its decision.
  const table = page.getByRole("table", { name: /investigation cases/i });
  await expect(table.getByText(/^\d\.\d{3}$/).first()).toBeVisible();
  await expect(table.getByText(/^(Approve|Review|Decline)$/).first()).toBeVisible();
  // The first case is previewed beside the queue; another row selects another case.
  const panel = page.getByRole("region", { name: "Case preview" });
  await expect(panel.getByText("Triggered reasons")).toBeVisible();
  const second = table.getByRole("link", { name: /preview/i }).nth(1);
  await second.click();
  await expect(page).toHaveURL(/[?&]case=/);
  await expect(second).toHaveAttribute("aria-current", "true");
  await expect(panel.getByRole("link", { name: "Open case" })).toBeVisible();

  await tabs.getByRole("link", { name: "Approved after review" }).click();
  await expect(page).toHaveURL(/tab=approved/);

  // On a phone the panel can't be shown, so the case is never fetched for it (no server action call).
  const panelLoads: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.headers()["next-action"]) panelLoads.push(r.url());
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/cases");
  await expect(page.getByRole("link", { name: /open case/i }).first()).toBeVisible();
  await page.waitForTimeout(1000);
  expect(panelLoads).toHaveLength(0);
  // The tab row scrolls sideways; the current tab is scrolled fully into view.
  await page.goto("/cases?tab=approved");
  const current = page.getByRole("navigation", { name: "Queue" }).getByRole("link", { name: "Approved after review" });
  await expect(current).toBeInViewport({ ratio: 1 });
});

test("analyst A triages a case: assign, comment, approve; a stale second approve gets a 409", async ({
  page,
  context,
}) => {
  await signIn(page, analystA);
  workedCase = await openActionableCase(page);

  // A second tab on the same case, loaded before the case is closed.
  const stale = await context.newPage();
  await stale.goto(workedCase);
  await expect(stale.getByRole("button", { name: "Approve", exact: true })).toBeEnabled();

  await assignToMe(page);

  // Comments live on the Activity tab, with the case timeline.
  await page.getByRole("navigation", { name: "Case views" }).getByRole("link", { name: /^Activity/ }).click();
  await expect(page).toHaveURL(/view=activity/);
  await page.getByLabel("Add comment").fill("Velocity burst from a new customer; amount far above history.");
  await page.getByRole("button", { name: "Add comment" }).click();
  await expect(page.getByText("Comment added.")).toBeVisible();
  // The comment joins the activity feed.
  await expect(page.getByText("Velocity burst from a new customer").first()).toBeVisible();

  await page.getByRole("button", { name: "Approve", exact: true }).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByLabel(/reason/i).fill("Customer confirmed the purchase by phone.");
  await dialog.getByRole("button", { name: /confirm/i }).click();
  await expect(page.getByText("Payment approved. The case is closed.")).toBeVisible();
  // A closed case reads as a state: the buttons give way to "Case closed".
  await expect(page.getByText("Case closed")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);

  // The stale tab still shows Approve; the API refuses the second override (409).
  await stale.getByRole("button", { name: "Approve", exact: true }).click();
  await stale.getByRole("alertdialog").getByRole("button", { name: /confirm/i }).click();
  await expect(stale.getByRole("alert").filter({ hasText: /closed|not allowed/i })).toBeVisible();
  await stale.close();

  // The related view: timeline and connection graph section.
  await page.goto(`${workedCase}?view=related`);
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Connection graph" })).toBeVisible();

  // Signing out ends the session: protected pages redirect to login again.
  await page.getByRole("button", { name: /account/i }).click();
  await page.getByRole("menuitem", { name: /sign out/i }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/cases");
  await expect(page).toHaveURL(/\/login/);
});

test("escalation: the analyst can't close it until an admin assigns them; then they can", async ({ browser }) => {
  test.skip(!admin, "needs the admin login in .users.json");
  test.setTimeout(120_000);
  const analystCtx = await browser.newContext();
  const adminCtx = await browser.newContext();
  const page = await analystCtx.newPage();
  const adminPage = await adminCtx.newPage();

  await signIn(page, analystA);
  const href = await openActionableCase(page, [workedCase]);
  await assignToMe(page);

  await page.getByRole("button", { name: "Escalate" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Escalate" }).click();
  await expect(page.getByText(/Case escalated/)).toBeVisible();
  // Escalation clears the assignee: the analyst can neither take it back nor close it.
  await expect(page.getByRole("button", { name: /^Assignee: unassigned/ })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Decline", exact: true })).toBeDisabled();
  await expect(page.getByText(/waiting for an admin to assign/i)).toBeVisible();

  // The admin assigns it to analyst A from the picker (analysts of the case's tenant).
  await signIn(adminPage, admin!);
  await adminPage.goto(href);
  await adminPage.getByRole("button", { name: /^Assignee:/ }).click();
  await adminPage.getByRole("menuitem", { name: analystA.email }).click();
  await expect(adminPage.getByText(`Assigned to ${analystA.email}.`)).toBeVisible();

  // Now the assignee closes it.
  await page.reload();
  await expect(page.getByRole("button", { name: /^Assignee: You/ })).toBeDisabled();
  await page.getByRole("button", { name: "Decline", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: /confirm/i }).click();
  await expect(page.getByText("Payment declined. The case is closed.")).toBeVisible();

  await analystCtx.close();
  await adminCtx.close();
});

test("analyst B (another tenant) cannot see analyst A's case", async ({ page }) => {
  test.skip(!workedCase, "needs the case from the triage test");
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
