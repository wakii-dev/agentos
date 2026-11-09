/**
 * Doanh nghiệp tự quan sát in a real browser (spec R-27, T-17), turned on from the header's "Thêm" menu (owner
 * 2026-11-08: the card is off the main screen until then): Demo's Accounting scenario (2 000 invoices,
 * close at 17:30) gives exactly one proposal with its numbers; "Xem nơi" turns on X-Ray on the bottleneck lens
 * and flies to the department; "Thử nếu như" opens the What-If filled in; "Chấp nhận" only records the choice
 * (no request but GET, none to the platform); "Bỏ qua" hides it. The card stays inside the viewport with all
 * of its content (1440×900 and 1280×720, both languages, panel open or not) and docks to a small chip while
 * "Hai tương lai" splits the office. Live without the platform explains the silence.
 */
import { copyFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { box, collectErrors, enter, overlaps, switchToLiveMode, VIEWPORTS } from "./helpers/shell";

const OUT = "test-results/showcase";
const KEEP = resolve(process.cwd(), "../../tmp/r3/showcase");

async function capture(page: Page, name: string): Promise<void> {
  mkdirSync(OUT, { recursive: true });
  mkdirSync(KEEP, { recursive: true });
  const file = `${OUT}/${name}.png`;
  await page.screenshot({ path: file });
  copyFileSync(file, `${KEEP}/${name}.png`);
}

/** Opens a secondary feature from the header's "Thêm" menu (owner 2026-11-08: off the main screen); the menu closes. */
async function openFromMore(page: Page, id: string): Promise<void> {
  const menu = page.getByTestId("more-menu");
  if (!(await menu.isVisible())) await page.getByTestId("more-button").click();
  const item = page.getByTestId(`more-item-${id}`);
  await expect(item).not.toHaveAttribute("aria-disabled", "true");
  await item.click();
  await expect(menu).toHaveCount(0);
}

/** Every request the page makes from now on, method and URL. */
function requests(page: Page): { method: string; url: string }[] {
  const out: { method: string; url: string }[] = [];
  page.on("request", (r) => out.push({ method: r.method(), url: r.url() }));
  return out;
}

const proposals = (page: Page) => page.evaluate(() => window.__livingEnterpriseStore!.getState().proposals);

/** The shell's margin to the viewport edge (src/ui/shell/layout.ts MARGIN). */
const MARGIN = 12;

/**
 * Where the card and everything in it end, against the viewport: the right-most descendant edge (text that
 * runs out of its cell included) and whether any box scrolls sideways.
 */
async function fitOf(el: Locator) {
  return el.evaluate((root) => {
    const r = root.getBoundingClientRect();
    let right = r.right;
    let what = "";
    let scrolls = "";
    for (const c of [root, ...root.querySelectorAll("*")]) {
      const b = c.getBoundingClientRect();
      if (b.width === 0 || b.height === 0) continue;
      if (b.right > right + 0.5) { right = b.right; what = (c.textContent ?? "").trim().slice(0, 60); }
      if (c.scrollWidth > c.clientWidth + 1 && getComputedStyle(c).overflowX !== "visible" && !c.classList.contains("truncate")) scrolls = (c.textContent ?? "").trim().slice(0, 60);
    }
    return { left: r.left, right: r.right, contentRight: right, what, scrolls, vw: window.innerWidth };
  });
}

/** Opens "Hai tương lai" on the office for Finance with two more digital workers (as the What-If does). */
async function openSplit(page: Page): Promise<void> {
  await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const n0 = s.workers.filter((w) => w.department === "finance" && w.baseState !== "OFFLINE").length;
    s.openWhatIf({ groupId: "finance", workers: n0 + 2, capacity: 1, budgetUsd: 100_000 });
    window.__livingEnterpriseStore!.getState().setSplit(true);
  });
  await expect(page.getByTestId("forecast-split")).toHaveAttribute("data-split", "on");
}

test.describe.configure({ mode: "serial" });
test.setTimeout(120_000);

test("Accounting's 2 000 invoices: exactly one proposal, with its numbers; accepting it sends nothing", async ({ page }) => {
  const errors = collectErrors(page);
  const sent = requests(page);
  await enter(page, "/office", { display: "watch" });
  await openFromMore(page, "watch");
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
  await openFromMore(page, "watch");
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
  await openFromMore(page, "watch");
  const card = page.getByTestId("watch-card");
  await expect(card).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("watch-dismiss").click();
  await expect(card).toHaveCount(0);
  await page.waitForTimeout(2_500);
  await expect(card).toHaveCount(0);
  expect((await proposals(page)).find((p) => p.id.startsWith("sla:finance:"))?.status).toBe("declined");
});

for (const viewport of VIEWPORTS) {
  for (const locale of ["vi", "en"] as const) {
    test(`the card and all of its content stay inside the viewport at ${viewport.width}×${viewport.height} (${locale})`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.addInitScript((l) => localStorage.setItem("living-enterprise.locale", l), locale);
      await enter(page, "/office", { display: "watch" });
      await openFromMore(page, "watch");
      const card = page.getByTestId("watch-card");
      await expect(card).toBeVisible({ timeout: 15_000 });
      const check = async (state: string) => {
        const f = await fitOf(card);
        expect(f.left, `${state}: the card starts off screen`).toBeGreaterThanOrEqual(0);
        expect(f.right, `${state}: the card passes the right margin`).toBeLessThanOrEqual(f.vw - MARGIN + 0.5);
        expect(f.contentRight, `${state}: "${f.what}" runs out of the card`).toBeLessThanOrEqual(f.right + 0.5);
        expect(f.scrolls, `${state}: a box scrolls sideways`).toBe("");
      };
      await check("open");
      await page.evaluate(() => window.__livingEnterpriseStore!.getState().setPanelOpen(true));
      await expect(page.getByTestId("right-panel")).toBeVisible();
      await expect.poll(async () => (await box(card)).x + (await box(card)).width, { timeout: 5_000 })
        .toBeLessThanOrEqual((await box(page.getByTestId("right-panel"))).x);
      await check("beside the panel");
      await page.getByTestId("watch-accept").click();
      await expect(card).toHaveAttribute("data-status", "accepted");
      await check("accepted");
      if (viewport.width === 1440 && locale === "vi") await capture(page, "watch-5-fit-panel");
    });
  }
}

for (const viewport of VIEWPORTS) {
  test(`while "Hai tương lai" is open the card docks out of both halves, and comes back after (${viewport.width}×${viewport.height})`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await enter(page, "/office", { display: "watch" });
    await openFromMore(page, "watch");
    const card = page.getByTestId("watch-card");
    await expect(card).toBeVisible({ timeout: 15_000 });
    const id = await card.getAttribute("data-group");

    await openSplit(page);
    const docked = page.getByTestId("watch-docked");
    await expect(docked).toBeVisible();
    await expect(card, "the full card covers the forecast half").toHaveCount(0);
    await expect(docked).toHaveAttribute("data-count", "1");
    await expect(docked).toContainText(/Điều phối viên AI/);
    const d = await box(docked);
    expect(d.x).toBeGreaterThanOrEqual(0);
    expect(d.x + d.width).toBeLessThanOrEqual(viewport.width - MARGIN + 0.5);
    expect(d.y + d.height).toBeLessThanOrEqual(viewport.height);
    await expect(page.getByTestId("split-next")).toBeVisible();
    const pieces = {
      now: await box(page.getByTestId("split-now")),
      next: await box(page.getByTestId("split-next")),
      bar: await box(page.getByTestId("split-scrubber").locator("xpath=ancestor::div[contains(@class,'glass')][1]")),
    };
    for (const [name, b] of Object.entries(pieces)) expect(overlaps(d, b), `the docked chip covers split ${name}`).toBe(false);
    const f = await fitOf(docked);
    expect(f.contentRight, `"${f.what}" runs out of the chip`).toBeLessThanOrEqual(f.right + 0.5);
    if (viewport.width === 1440) await capture(page, "watch-6-docked");

    // A second later (the coordinator polls once a second) it is still docked.
    await page.waitForTimeout(1_500);
    await expect(card).toHaveCount(0);
    await expect(docked).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(page.getByTestId("forecast-split")).toHaveCount(0);
    await expect(docked).toHaveCount(0);
    await expect(card).toBeVisible();
    await expect(card).toHaveAttribute("data-group", id ?? "");
  });
}

test("Live without the platform: no proposal, and the card says nothing has been read", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  await openFromMore(page, "watch");
  await switchToLiveMode(page);
  await expect(page.getByTestId("watch-card")).toHaveCount(0);
  const quiet = page.getByTestId("watch-quiet");
  await expect(quiet).toBeVisible({ timeout: 10_000 });
  await quiet.locator("summary").click();
  await expect(quiet).toContainText(/Chưa đọc được dữ liệu|Nothing read/);
  await capture(page, "watch-4-live");
});
