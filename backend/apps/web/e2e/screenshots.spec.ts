import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

/**
 * Review screenshots of every page at desktop, tablet and phone widths, saved to
 * e2e/screenshots/. Not part of the acceptance run: SCREENSHOTS=1 npx playwright test screenshots
 */
test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to capture review screenshots");

interface Login {
  email: string;
  password: string;
}
const users = JSON.parse(readFileSync(path.join(__dirname, ".users.json"), "utf-8")) as Login[];
const analystA = users.find((u) => u.email.startsWith("analyst-a"))!;
const admin = users.find((u) => u.email.startsWith("admin"));

const SIZES = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "tablet", width: 834, height: 1112 },
  { name: "mobile", width: 390, height: 844 },
] as const;

const OUT = path.join(__dirname, "screenshots");

/** The dev server's floating Next.js badge is not part of the product. */
async function hideDevOverlay(page: Page) {
  await page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
}

async function shoot(page: Page, name: string) {
  // Let fonts and streamed Suspense boundaries settle.
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  await hideDevOverlay(page);
  for (const size of SIZES) {
    await page.setViewportSize({ width: size.width, height: size.height });
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(OUT, `${name}-${size.name}.png`), fullPage: true });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

async function signIn(page: Page, login: Login) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(login.email);
  await page.getByLabel("Password").fill(login.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

test("signed-out pages", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // A full-page capture never scrolls: show the scroll-driven reveals in their final state
  // and walk the page once so every lazy product image has loaded.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += 600) {
      window.scrollTo(0, y);
      await new Promise((r) => setTimeout(r, 60));
    }
    window.scrollTo(0, 0);
  });
  await shoot(page, "landing");
  await page.emulateMedia({ reducedMotion: null });
  await page.goto("/login");
  await expect(page.getByLabel("Email")).toBeVisible();
  await shoot(page, "login");
});

test("analyst console pages", async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page, analystA);
  await expect(page.getByRole("heading", { name: "Decisions per hour" })).toBeVisible();
  await shoot(page, "overview");

  await page.goto("/rules");
  await expect(page.getByRole("table").first()).toBeVisible();
  await shoot(page, "rules");

  await page.goto("/cases");
  await expect(page.getByRole("link", { name: /open case/i }).first()).toBeVisible();
  await shoot(page, "cases");

  await page.goto("/cases?status=summarized");
  await page.getByRole("link", { name: /open case/i }).first().click();
  await expect(page.getByRole("heading", { name: "Actions" })).toBeVisible();
  await shoot(page, "case-summarized");

  await page.goto("/overview?window=7d");
  await expect(page.getByRole("heading", { name: "Decisions per hour" })).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.screenshot({ path: path.join(OUT, "overview-7d-desktop.png"), fullPage: true });
});

test("admin overview (LLM spend)", async ({ page }) => {
  test.skip(!admin, "no admin login in .users.json");
  await signIn(page, admin!);
  await expect(page.getByRole("heading", { name: "LLM spend" })).toBeVisible();
  await page.screenshot({ path: path.join(OUT, "overview-admin-desktop.png"), fullPage: true });
});
