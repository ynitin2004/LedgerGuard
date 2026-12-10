import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

/**
 * The public landing page and the two read-only console pages (overview, rules & models),
 * against the real stack. Logins come from e2e/.users.json.
 */
interface Login {
  email: string;
  password: string;
}
const users = JSON.parse(readFileSync(path.join(__dirname, ".users.json"), "utf-8")) as Login[];
const analystA = users.find((u) => u.email.startsWith("analyst-a"))!;
const admin = users.find((u) => u.email.startsWith("admin"));

async function signIn(page: Page, login: Login) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(login.email);
  await page.getByLabel("Password").fill(login.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

test("the landing page is public and offers sign-in", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/$/); // no redirect to /login
  await expect(page.getByRole("heading", { level: 1, name: /decided and explained/i })).toBeVisible();
  await expect(page.getByText(/synthetic data/i).first()).toBeVisible();
  // The hero shows the engine deciding, in the console's frame, and says it is an illustration.
  const stream = page.getByRole("figure", { name: "Decision stream" });
  await expect(stream).toBeVisible();
  await expect(stream.getByText(/illustration on synthetic data/i)).toBeVisible();
  await expect(stream.getByRole("list", { name: "Recent decisions" }).getByRole("listitem").first()).toBeVisible();
  // The loop can be paused (WCAG 2.2.2).
  const pause = stream.getByRole("button", { name: /pause the decision stream/i });
  await pause.click();
  await expect(stream.getByRole("button", { name: /resume the decision stream/i })).toHaveAttribute("aria-pressed", "true");
  // Real console screens further down the page.
  await expect(page.getByRole("img", { name: /case queue/i }).first()).toBeAttached();
  // The pinned story and the atomic-write drawing are present.
  await expect(page.getByRole("heading", { name: "Follow one flagged payment" })).toBeAttached();
  await expect(page.getByText(/stacked inside one Postgres transaction/i)).toBeAttached();
  // Latency is always reported as p50 / p93 / p97 / p99, each with its source.
  for (const p of ["p50", "p93", "p97", "p99"]) {
    await expect(page.getByText(p, { exact: true }).first()).toBeVisible();
  }
  await expect(page.getByText("docs/BENCHMARK.md").first()).toBeVisible();
  const header = page.getByRole("banner");
  await expect(header.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  await expect(header.getByRole("link", { name: "Open console" })).toHaveAttribute("href", "/overview");
  // GitHub appears once, in the footer only.
  const github = page.locator('a[href="https://github.com/ynitin2004/LedgerGuard"]');
  await expect(github).toHaveCount(1);
  await expect(page.getByRole("contentinfo").locator('a[href="https://github.com/ynitin2004/LedgerGuard"]')).toBeVisible();
  // Only "/" became public: the console still requires a session.
  await page.goto("/overview");
  await expect(page).toHaveURL(/\/login/);
});

test("analyst A sees the overview with KPI numbers and the rules table", async ({ page }) => {
  await signIn(page, analystA);

  const kpis = page.getByRole("region", { name: "Key figures" });
  await expect(kpis).toBeVisible();
  for (const label of ["Payments decided", "Decline rate", "Review rate", "Open cases"]) {
    await expect(kpis.getByText(label)).toBeVisible();
  }
  // Each KPI value is a number or a percentage (never empty or invented).
  const values = kpis.locator("dd.font-mono");
  await expect(values).toHaveCount(4);
  for (const v of await values.allTextContents()) expect(v).toMatch(/^(\d[\d,]*|\d+\.\d%|—)$/);
  await expect(page.getByText("Your tenant")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Decisions per hour" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "System health" })).toBeVisible();
  // Analysts never see the admin-only LLM spend.
  await expect(page.getByRole("heading", { name: "LLM spend" })).toHaveCount(0);

  // Window switcher keeps the choice in the URL.
  await page.getByRole("link", { name: "Last 7 days" }).click();
  await expect(page).toHaveURL(/window=7d/);
  await expect(kpis.getByText("Last 7 days")).toBeVisible();

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Rules" }).click();
  await expect(page).toHaveURL(/\/rules/);
  await expect(page.getByRole("heading", { level: 1, name: "Rules", exact: true })).toBeVisible();
  const table = page.getByRole("table", { name: /risk rules/i });
  await expect(table).toBeVisible();
  await expect(table.getByRole("rowheader", { name: "VELOCITY_5M" })).toBeVisible();
  await expect(table.getByText("velocity_5m ≥ 4")).toBeVisible();
  await expect(page.getByText(/rules@\d+\.\d+\+model@v\d+\+thresholds@\d+\.\d+/).first()).toBeVisible();
});

test("the Models page shows training-time tiles, and an empty state without weekly metrics", async ({ page }) => {
  await signIn(page, analystA);
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Models" }).click();
  await expect(page).toHaveURL(/\/models/);
  const tiles = page.getByRole("region", { name: /held-out at training time/i });
  for (const label of ["Precision", "Recall", "F1", "PR-AUC"]) {
    await expect(tiles.getByText(label, { exact: true })).toBeVisible();
  }
  // Every tile value is a percentage or a 4-decimal PR-AUC, never invented text.
  for (const v of await tiles.locator("dd.font-mono").allTextContents()) expect(v).toMatch(/^(\d+\.\d%|0\.\d{4}|—)$/);
  await expect(page.getByRole("heading", { name: "Challenger against champion" })).toBeVisible();
  await expect(page.getByRole("table", { name: /registered models/i })).toBeVisible();
  // Analyst A's tenant has no metric runs: a real empty state, no chart.
  await expect(page.getByText("No weekly metrics for your API clients yet")).toBeVisible();
  await expect(page.getByRole("img", { name: /per week/i })).toHaveCount(0);
});

test("an admin sees weekly metrics with the templated call-out", async ({ page }) => {
  test.skip(!admin, "no admin login in .users.json");
  await signIn(page, admin!);
  await page.goto("/models");
  await expect(page.getByRole("img", { name: /per week/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What the numbers say" })).toBeVisible();
  await expect(page.getByText(/In the week of/)).toBeVisible();
  // A week that isn't fully matured is named as partial and kept out of the latest-week figures.
  const callout = page.getByRole("region", { name: "What the numbers say" });
  const partial = callout.getByText(/(is|are) partial \(payments up to/);
  if (await partial.count()) {
    const partialWeek = (await partial.textContent())!.match(/The week of (\w+ \d+)/)![1];
    await expect(callout.getByText(/^In the week of/)).not.toContainText(partialWeek);
  }
  await page.getByRole("tab", { name: "Recall, decline" }).click();
  await expect(page.getByRole("img", { name: /Recall at decline per week/i })).toBeVisible();
});
