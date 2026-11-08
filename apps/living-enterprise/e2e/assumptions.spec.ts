/**
 * Settings → "Bảng giả định" on the real page (spec R-32, T-11): an empty table is N/A, "Lưu bản mới" numbers and
 * dates a version, the "theo giả định · bản n · ngày" tag is always on (the DEMO switch does not hide it), the
 * table survives a reload from this browser's storage, an older version can be picked for the visit, nothing
 * is ever sent (every request is a GET), a corrupt stored table is dropped with one line, and in Demo saving
 * a table changes no number on screen.
 */
import { expect, test, type Page } from "@playwright/test";
import { enter, switchToLiveMode } from "./helpers/shell";

const KEY = "le.assumptions.v1";
const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit" }).format(Date.now());

/** A BFF that answers nothing useful: Live stays read-only and this spec is about the table, not the feed. */
async function quietBff(page: Page): Promise<void> {
  await page.route("**/bff/api/**", (route) => route.fulfill({ status: 503, body: "" }));
}

/** Every request the page makes, so the spec can prove the table never leaves the browser. */
function recordRequests(page: Page): { method: string; url: string; body: string | null }[] {
  const out: { method: string; url: string; body: string | null }[] = [];
  page.on("request", (r) => out.push({ method: r.method(), url: r.url(), body: r.postData() }));
  return out;
}

async function openEditor(page: Page): Promise<void> {
  const editor = page.getByTestId("assumptions-editor");
  if (!(await editor.evaluate((el) => (el as HTMLDetailsElement).open))) await editor.locator("summary").click();
  await expect(page.getByTestId("assumptions-form")).toBeVisible();
}

async function saveVersion(page: Page, cells: Record<string, string>, role: string): Promise<void> {
  await openEditor(page);
  for (const [id, value] of Object.entries(cells)) await page.getByTestId(`assumption-${id}`).fill(value);
  await page.getByTestId("assumption-enteredByRole").fill(role);
  await page.getByTestId("assumptions-save").click();
}

const label = (page: Page) => page.getByTestId("assumptions-current-label");

test("Live: empty is N/A; saving numbers a dated version tagged 'theo giả định'; reload keeps it; an older one can be picked; nothing is sent", async ({ page }) => {
  test.setTimeout(150_000);
  const requests = recordRequests(page);
  await quietBff(page);
  await enter(page, "/settings");
  await switchToLiveMode(page);
  const section = page.getByTestId("assumptions-section");
  await expect(section).toBeVisible();
  await expect(page.getByTestId("assumptions-demo-note")).toHaveCount(0);
  await expect(page.getByTestId("assumptions-current")).toHaveText("Chưa có bản nào: mọi ô là N/A.");

  // A bad cell blocks saving.
  await openEditor(page);
  await page.getByTestId("assumption-delayRatePerHourUsd-finance").fill("1.000");
  await page.getByTestId("assumption-enteredByRole").fill("Giám đốc tài chính");
  await expect(page.getByTestId("assumptions-save")).toBeDisabled();
  await expect(page.getByTestId("assumptions-invalid")).toHaveText("1 ô chưa đúng");

  await saveVersion(page, { "slaTarget-finance": "17:30", "delayRatePerHourUsd-finance": "42.5", "teamCostUsdPerMonth-finance": "9000", setupCostUsdPerWorker: "1200" }, "Giám đốc tài chính");
  await expect(label(page)).toHaveText(`theo giả định · bản 1 · ${today()}`);
  await expect(page.getByTestId("assumptions-saved")).toHaveText("Đã lưu bản 1");
  const stored = await page.evaluate((k) => JSON.parse(localStorage.getItem(k) ?? "[]"), KEY);
  expect(stored).toEqual([{
    version: 1, savedAt: today(), enteredByRole: "Giám đốc tài chính", slaTarget: { finance: "17:30" },
    delayRatePerHourUsd: { finance: 42.5 }, teamCostUsdPerMonth: { finance: 9000 }, setupCostUsdPerWorker: 1200,
  }]);

  // The tag is always on: the DEMO-label switch neither shows nor hides it.
  const demoSwitch = page.getByTestId("settings-demo-labels");
  await demoSwitch.click();
  await expect(label(page)).toBeVisible();
  await demoSwitch.click();
  await expect(label(page)).toBeVisible();
  await expect(label(page)).not.toContainText(/đo được|measured/i);

  // A second version, then back to the first for this visit.
  await saveVersion(page, { "delayRatePerHourUsd-finance": "50" }, "Kế toán trưởng");
  await expect(label(page)).toHaveText(`theo giả định · bản 2 · ${today()}`);
  await openEditor(page);
  const history = page.getByTestId("assumptions-history");
  await expect(history.getByRole("listitem")).toHaveCount(2);
  await expect(page.getByTestId("assumptions-version-2")).toContainText(`Bản 2 · ${today()} · Kế toán trưởng`);
  await expect(page.getByTestId("assumptions-version-1")).toContainText(`Bản 1 · ${today()} · Giám đốc tài chính`);
  await page.getByRole("button", { name: "Dùng bản 1" }).click();
  await expect(label(page)).toHaveText(`theo giả định · bản 1 · ${today()}`);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().assumptions.current?.version)).toBe(1);

  // Reload: the table is still in this browser; the newest version is used again.
  await enter(page, "/settings");
  await switchToLiveMode(page);
  await expect(label(page)).toHaveText(`theo giả định · bản 2 · ${today()}`);
  await openEditor(page);
  await expect(page.getByTestId("assumption-delayRatePerHourUsd-finance")).toHaveValue("50");
  await expect(page.getByTestId("assumption-slaTarget-finance")).toHaveValue("17:30");

  // Nothing left the browser: every request was a read (GET, or the app's HEAD probe of its own model file)
  // without a body, every platform request a GET, and none carries the table.
  expect(requests.length).toBeGreaterThan(0);
  for (const r of requests) {
    expect(["GET", "HEAD"], r.url).toContain(r.method);
    if (r.url.includes("/bff/")) expect(r.method, r.url).toBe("GET");
    expect(r.body, r.url).toBeNull();
    expect(decodeURIComponent(r.url)).not.toContain("Giám đốc tài chính");
  }
});

test("a corrupt stored table is dropped: one line says so and every cell is N/A", async ({ page }) => {
  await page.addInitScript((k) => localStorage.setItem(k, "{not json"), KEY);
  await enter(page, "/settings");
  await expect(page.getByTestId("assumptions-corrupt")).toHaveText("Bảng đã lưu bị hỏng nên đã bỏ; mọi ô hiện N/A. Lưu bản mới để dùng lại.");
  await expect(page.getByTestId("assumptions-current")).toHaveText("Chưa có bản nào: mọi ô là N/A.");
});

test("Demo: the section says scripted numbers are used, and saving a table changes no number on screen", async ({ page }) => {
  test.setTimeout(120_000);
  await enter(page, "/settings", { display: "detail" });
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.pause(); });
  await expect(page.getByTestId("assumptions-demo-note")).toHaveText("Demo dùng số kịch bản; bảng này chỉ áp cho chế độ Trực tiếp.");
  const kpis = page.getByTestId("kpi-bar");
  await expect(kpis).toBeVisible();
  const before = await kpis.innerText();
  await saveVersion(page, { "delayRatePerHourUsd-finance": "999", "teamCostUsdPerMonth-finance": "123456", setupCostUsdPerWorker: "5000" }, "Giám đốc");
  await expect(label(page)).toBeVisible();
  expect(await kpis.innerText()).toBe(before);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().mode)).toBe("demo");
});
