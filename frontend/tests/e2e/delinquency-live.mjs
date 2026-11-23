// Invoked by the service's disposable-DB pytest harness, not the mock-IAM Playwright suite.
import { chromium, expect as baseExpect } from "@playwright/test";
const expect = baseExpect.configure({ timeout: 30000 });
const base = process.env.E2E_BASE_URL;
const account = process.env.E2E_ACCOUNT_ID;
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext();
  const login = await fetch(`${process.env.E2E_IAM_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: "exec001",
      password: process.env.E2E_PASSWORD,
    }),
  });
  if (!login.ok) throw new Error("Disposable IAM login failed");
  const { access_token } = await login.json();
  await context.addCookies([
    {
      name: "iam_access_token",
      value: access_token,
      url: base,
      httpOnly: true,
      sameSite: "Lax",
    },
  ]);
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  await page.goto(`${base}/delinquency/accounts`, {
    waitUntil: "domcontentloaded",
    timeout: 90000,
  });
  await expect(
    page.getByRole("heading", { name: "Delinquent accounts", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: account, exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: account, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Account timeline" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "DPD history", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Overdue amount history", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "DELINQUENCY_CURED", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Delinquency management" }),
  ).toBeVisible();
  await expect(
    page.getByText("Bucket distribution", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Cure history", exact: true }).click();
  await expect(
    page.getByRole("cell", { name: "DELINQUENCY_CURED", exact: true }),
  ).toBeVisible();
  const anonymous = await browser.newPage();
  await anonymous.goto(`${base}/delinquency`);
  await expect(
    anonymous.getByRole("heading", { name: "Sign in required" }),
  ).toBeVisible();
  if (process.env.E2E_SCREENSHOT) {
    await expect(
      page.getByRole("heading", { name: "Cure history", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("cell", { name: "DELINQUENCY_CURED", exact: true }),
    ).toBeVisible();
    await page.screenshot({ path: process.env.E2E_SCREENSHOT, fullPage: true });
  }
  console.log(
    "Live browser workflow passed: IAM cookie → account list → details/charts → dashboard → cure history; anonymous access denied.",
  );
} finally {
  await browser.close();
}
