// Invoked by Collections' disposable cross-service test with RUN_COMMUNICATION_BROWSER=1.
import { chromium, expect as baseExpect } from "@playwright/test";
const expect = baseExpect.configure({ timeout: 30000 });
const base = process.env.E2E_BASE_URL;
const browser = await chromium.launch({ headless: true });
async function login(username) {
  const response = await fetch(`${process.env.E2E_IAM_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password: process.env.E2E_PASSWORD }),
  });
  if (!response.ok) throw new Error("Disposable IAM login failed");
  const { access_token } = await response.json();
  const context = await browser.newContext();
  await context.addCookies([
    {
      name: "iam_access_token",
      value: access_token,
      url: base,
      httpOnly: true,
      sameSite: "Lax",
    },
  ]);
  return context;
}
try {
  const context = await login("agent001");
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  await page.goto(`${base}/collections/communications`, {
    timeout: 90000,
    waitUntil: "domcontentloaded",
  });
  await expect(
    page.getByRole("heading", { name: "Communications", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Sandbox mode · No real SMS or email is sent.", {
      exact: false,
    }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("cell", { name: "SMS E2E_SMS Simulated", exact: false })
      .first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Compose", exact: true }).click();
  await page
    .getByLabel("Authorized case", { exact: true })
    .selectOption(process.env.E2E_CASE_ID);
  const template = page.getByLabel("Approved template");
  await expect(template.locator("option")).toHaveCount(2);
  await template.selectOption({ label: "Synthetic integration template" });
  await page
    .getByLabel("Intended notification reference")
    .fill("browser-notice-" + Date.now());
  await page
    .getByRole("button", { name: "Preview and check eligibility" })
    .click();
  await expect(
    page.getByRole("button", { name: "Queue sandbox message" }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Queue sandbox message" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Sandbox only." }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "History", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("cell", { name: "Queued", exact: true }),
  ).toBeVisible();
  await page.goto(`${base}/collections/cases/${process.env.E2E_CASE_ID}`, {
    waitUntil: "domcontentloaded",
  });
  await page.getByRole("tab", { name: "Communications", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Communication history", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Queued", exact: true }),
  ).toBeVisible();
  if (process.env.E2E_SCREENSHOT)
    await page.screenshot({ path: process.env.E2E_SCREENSHOT, fullPage: true });
  const denied = await login("agent002");
  const deniedPage = await denied.newPage();
  await deniedPage.goto(`${base}/collections/cases/${process.env.E2E_CASE_ID}`);
  await expect(
    deniedPage.getByRole("heading", {
      name: "You no longer have access to this case",
    }),
  ).toBeVisible();
  const anonymous = await browser.newPage();
  await anonymous.goto(`${base}/collections/communications`);
  await expect(
    anonymous.getByRole("heading", { name: "Sign in required" }),
  ).toBeVisible();
  console.log(
    "Live communications browser passed: real IAM cookie, dashboard/history, compose/preview/queue, case tab, unauthorized case and anonymous denial.",
  );
} finally {
  await browser.close();
}
