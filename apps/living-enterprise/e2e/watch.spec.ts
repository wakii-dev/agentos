/**
 * Doanh nghiệp tự quan sát in a real browser (spec R-27, T-17): Demo's Accounting scenario (2 000 invoices,
 * close at 17:30) gives exactly one proposal with its numbers; "Xem nơi" turns on X-Ray on the bottleneck lens
 * and flies to the department; "Thử nếu như" opens the What-If filled in; "Chấp nhận" only records the choice
 * (no request but GET, none to the platform); "Bỏ qua" hides it. Live without the platform explains the silence.
 */
import { copyFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { collectErrors, enter, switchToLiveMode } from "./helpers/shell";

const OUT = "test-results/showcase";
const KEEP = resolve(process.cwd(), "../../tmp/r3/showcase");

async function capture(page: Page, name: string): Promise<void> {
  mkdirSync(OUT, { recursive: true });
  mkdirSync(KEEP, { recursive: true });
  const file = `${OUT}/${name}.png`;
  await page.screenshot({ path: file });
  copyFileSync(file, `${KEEP}/${name}.png`);
}

/** Every request the page makes from now on, method and URL. */
function requests(page: Page): { method: string; url: string }[] {
  const out: { method: string; url: string }[] = [];
  page.on("request", (r) => out.push({ method: r.method(), url: r.url() }));
  return out;
}

const proposals = (page: Page) => page.evaluate(() => window.__livingEnterpriseStore!.getState().proposals);

test.describe.configure({ mode: "serial" });
test.setTimeout(120_000);

test("Accounting's 2 000 invoices: exactly one proposal, with its numbers; accepting it sends nothing", async ({ page }) => {
  const errors = collectErrors(page);
  const sent = requests(page);
  await enter(page, "/office", { display: "watch" });
  const card = page.getByTestId("watch-card");
  await expect(card).toBeVisible({ timeout: 15_000 });
  await expect(card).toHaveAttribute("data-group", "finance");
  await expect(card).toHaveAttribute("data-count", "1");
  await expect(card).toHaveAttribute("data-kind", /add-workers|move-workers/);
  await expect(page.getByTestId("watch-sentence")).toContainText(/2[.,]000/);
  await expect(page.getByTestId("watch-ev-sla")).toContainText("17:30");
  await expect(page.getByTestId("watch-ev-extra")).toContainText("2");
  await capture(page, "watch-1-card");

  // Through the hero mission the scenario stays one proposal.
  for (let i = 0; i < 5; i++) {
    await page.waitForTimeout(2_000);
    await expect(card).toHaveAttribute("data-count", "1");
    await expect(card).toHaveAttribute("data-group", "finance");
  }
  expect((await proposals(page)).filter((p) => p.status === "open")).toHaveLength(1);

  // "Xem nơi": X-Ray on the bottleneck lens, the camera on the department.
  await page.getByTestId("watch-show").click();
  const shown = await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return { xray: s.xray, focused: s.focusedDepartment, camera: s.camera.department ?? null }; });
  expect(shown).toEqual({ xray: { on: true, lens: "bottleneck" }, focused: "finance", camera: "finance" });

  const mark = sent.length;
  await page.getByTestId("watch-accept").click();
  await expect(page.getByTestId("watch-accepted")).toBeVisible();
  await expect(card).toHaveAttribute("data-status", "accepted");
  const [decided] = (await proposals(page)).filter((p) => p.id.startsWith("sla:finance:"));
  expect(decided.status).toBe("accepted");
  await capture(page, "watch-2-accepted");
  await page.waitForTimeout(1_500);
  const after = sent.slice(mark);
  expect(after.filter((r) => r.method !== "GET"), "a request other than GET").toEqual([]);
  expect(after.filter((r) => /\/bff\/|\/api\//.test(r.url)), "a request to the platform").toEqual([]);
  // The whole visit: nothing ever written anywhere (the scene's HEAD probe of its own model file is a read).
  expect(sent.filter((r) => !["GET", "HEAD"].includes(r.method)), "a write request").toEqual([]);

  await page.getByTestId("watch-hide").click();
  await expect(card).toHaveCount(0);
  expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
});

test("'Thử nếu như' opens the What-If with the change filled in", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  await expect(page.getByTestId("watch-card")).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("watch-whatif").click();
  await expect(page).toHaveURL(/\/economy$/);
  const { whatIf, n0 } = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    return { whatIf: s.whatIf, n0: s.workers.filter((w) => w.department === "finance" && w.baseState !== "OFFLINE").length };
  });
  expect(whatIf).toMatchObject({ groupId: "finance", workers: n0 + 2, capacity: 1 });
  expect(whatIf!.budgetUsd).toBeGreaterThan(0);
  await expect(page.getByTestId("watch-card"), "the card belongs to the office view").toHaveCount(0);
  await capture(page, "watch-3-whatif");
});

test("'Bỏ qua' dismisses it for the session", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  const card = page.getByTestId("watch-card");
  await expect(card).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("watch-dismiss").click();
  await expect(card).toHaveCount(0);
  await page.waitForTimeout(2_500);
  await expect(card).toHaveCount(0);
  expect((await proposals(page)).find((p) => p.id.startsWith("sla:finance:"))?.status).toBe("declined");
});

test("Live without the platform: no proposal, and the card says nothing has been read", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  await switchToLiveMode(page);
  await expect(page.getByTestId("watch-card")).toHaveCount(0);
  const quiet = page.getByTestId("watch-quiet");
  await expect(quiet).toBeVisible({ timeout: 10_000 });
  await quiet.locator("summary").click();
  await expect(quiet).toContainText(/Chưa đọc được dữ liệu|Nothing read/);
  await capture(page, "watch-4-live");
});
