/**
 * "Hỏi là bay tới" in a real browser (spec R-19): the executive opens it from the header's "Thêm" menu (owner
 * 2026-11-08: Ask is off the main screen; the stage pill gives work), types a question in the stage bar, the
 * camera flies to the answer (store.camera.seq + 1, the answer's target, there within 1.6 s by the rig's
 * own position in `window.__le_scene`) and the answer card stands over the office with its figure, its
 * source and two follow-ups. A question not understood leaves the camera where it is. Live Mode (fake BFF
 * that answers nothing) asks only, every figure N/A, GET requests only. One capture per state lands in
 * the repo's gitignored tmp/r3/ask/.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { collectErrors, enter, switchToLiveMode } from "./helpers/shell";

const CAPTURE_DIR = "../../tmp/r3/ask";
async function shot(page: Page, name: string): Promise<void> {
  // The card fades in: capture it whole, not mid-fade.
  const card = page.getByTestId("ask-answer");
  if (await card.isVisible()) await expect.poll(() => card.evaluate((el) => getComputedStyle(el).opacity), { timeout: 5_000 }).toBe("1");
  await mkdir(CAPTURE_DIR, { recursive: true });
  await writeFile(`${CAPTURE_DIR}/${name}.png`, await page.screenshot());
}

declare global {
  interface Window { __leAsk?: { seq0: number; seqAt: number | null; samples: [number, number, number, number][] } }
}

/** From the next camera request on, sample where the rig's camera is, every frame, for 3.5 s. */
async function recordFlight(page: Page): Promise<void> {
  await page.evaluate(() => {
    const st = window.__livingEnterpriseStore!;
    const rec = { seq0: st.getState().camera.seq, seqAt: null as number | null, samples: [] as [number, number, number, number][] };
    window.__leAsk = rec;
    const unsub = st.subscribe((s) => s.camera.seq, (seq) => {
      if (rec.seqAt !== null || seq <= rec.seq0) return;
      unsub();
      rec.seqAt = performance.now();
      // Where the camera stands when asked: the rig moves it on its next frame, never inside this call.
      const p0 = window.__le_scene!.position;
      rec.samples.push([rec.seqAt, p0[0], p0[1], p0[2]]);
      const tick = () => {
        const p = window.__le_scene!.position;
        rec.samples.push([performance.now(), p[0], p[1], p[2]]);
        if (performance.now() - (rec.seqAt as number) < 3500) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
  });
}

/** Ms from the request until the camera is within 5 % of its travel (min 5 cm) of where it came to rest. */
async function arrivalMs(page: Page): Promise<{ ms: number; travel: number; trace: string }> {
  await expect.poll(() => page.evaluate(() => { const r = window.__leAsk!; return r.seqAt !== null && performance.now() - r.seqAt > 3600; }), { timeout: 15_000 }).toBe(true);
  const { seqAt, samples } = await page.evaluate(() => window.__leAsk!);
  const end = samples[samples.length - 1];
  const dist = (s: [number, number, number, number]) => Math.hypot(s[1] - end[1], s[2] - end[2], s[3] - end[3]);
  const travel = dist(samples[0]);
  const tol = Math.max(0.05 * travel, 0.05);
  let at = samples[0][0];
  for (let i = samples.length - 1; i >= 0; i--) { if (dist(samples[i]) > tol) { at = samples[Math.min(i + 1, samples.length - 1)][0]; break; } }
  const trace = samples.filter((s, i) => i === 0 || dist(s) !== dist(samples[i - 1])).map((s) => `${Math.round(s[0] - (seqAt as number))}ms:${dist(s).toFixed(2)}m`).join(" ");
  return { ms: at - (seqAt as number), travel, trace };
}

/**
 * The first seconds after load compile shaders and upload the building (1–5 frames a second on the GPU lane):
 * a flight timed then measures the warm-up, not the camera. Wait until the scene draws ≥ 10 frames a second.
 */
async function warm(page: Page): Promise<void> {
  await expect.poll(async () => {
    const a = await page.evaluate(() => window.__le_scene?.frame ?? 0);
    await page.waitForTimeout(1000);
    return (await page.evaluate(() => window.__le_scene?.frame ?? 0)) - a;
  }, { timeout: 90_000, intervals: [0] }).toBeGreaterThanOrEqual(10);
}

const store = (page: Page) => page.evaluate(() => {
  const s = window.__livingEnterpriseStore!.getState();
  return { seq: s.camera.seq, preset: s.camera.preset, department: s.camera.department ?? null, workerId: s.camera.workerId ?? null, hovered: s.hoveredWorkerId, selected: s.selectedWorkerId, open: s.commandBar.open, phase: s.commission.phase, kind: s.ask.answer?.kind ?? null };
});

/** The office stands still on the hero mission at 60 s: Finance holds the 2,000-invoice queue (R-27). */
async function heroAt60s(page: Page): Promise<void> {
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.selectMission("m_today"); s.seek(60_000); s.pause(); });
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

async function askInBar(page: Page, text: string): Promise<void> {
  await openFromMore(page, "ask");
  const input = page.getByTestId("command-input");
  await expect(input).toBeVisible({ timeout: 15_000 });
  await input.fill(text);
}

test.describe.configure({ mode: "serial" });

test("Demo: a question flies the camera to the answer within 1.6 s and the card answers with its numbers", async ({ page }) => {
  test.setTimeout(180_000);
  const errors = collectErrors(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await enter(page, "/office");
  // The pill on the stage gives work; asking is in the "Thêm" menu.
  await expect(page.getByTestId("command-pill")).toContainText(/Giao việc|Give work/, { timeout: 30_000 });
  await expect(page.getByTestId("command-pill")).not.toContainText(/Hỏi|Ask/);
  await heroAt60s(page);
  await warm(page);
  await askInBar(page, "Có việc nào sắp trễ hạn không?");
  await expect(page.getByTestId("command-composer")).toHaveAttribute("data-route", "question");
  await expect(page.getByTestId("command-start")).toHaveText(/Hỏi|Ask/);
  await shot(page, "1-composer-question");

  const before = await store(page);
  await recordFlight(page);
  await page.getByTestId("command-input").press("Enter");
  const card = page.getByTestId("ask-answer");
  await expect(card).toBeVisible({ timeout: 10_000 });
  await expect(card).toHaveAttribute("data-ask-target", "department:finance");
  await expect(card).toHaveAttribute("data-ask-kind", "sla-risk");
  const after = await store(page);
  expect(after.seq).toBe(before.seq + 1);
  expect(after.department).toBe("finance");
  expect(after.open).toBe(false);
  expect(after.phase).toBe("idle");
  await expect(page.getByTestId("ask-figure")).toHaveText(/^\d\d:\d\d$/);
  await expect(page.getByTestId("ask-text")).toContainText(/hoá đơn/);
  await expect(page.getByTestId("ask-text")).toContainText(/Cần thêm 2 nhân viên số/);
  await expect(page.getByTestId("ask-source")).toHaveText(/^Nguồn: .* · số liệu lúc \d\d:\d\d$/);
  await expect(page.getByTestId("ask-follow-ups").locator("button")).toHaveCount(2);
  const flight = await arrivalMs(page);
  console.log(`[ask] flight to finance: ${Math.round(flight.ms)} ms, ${flight.travel.toFixed(2)} m (${flight.trace})`);
  expect(flight.travel, "the camera did not move to the department").toBeGreaterThan(0.5);
  expect(flight.ms, `the camera took ${Math.round(flight.ms)} ms to arrive; distance to rest by time: ${flight.trace}`).toBeLessThanOrEqual(1600);
  await shot(page, "2-answer-department");

  // A follow-up asks in one click and flies again.
  await recordFlight(page);
  await page.getByTestId("ask-follow").first().click();
  await expect(card).toHaveAttribute("data-ask-kind", "busiest");
  expect((await store(page)).seq).toBe(after.seq + 1);

  // The longest approval wait: the camera goes to the person who decides (by role); no profile opens.
  await askInBar(page, "Ai đang chờ duyệt lâu nhất?");
  await page.getByTestId("command-start").click();
  await expect(card).toHaveAttribute("data-ask-kind", "longest-approval");
  await expect(card).toHaveAttribute("data-ask-target", /^worker:/);
  const target = (await card.getAttribute("data-ask-target"))!.slice("worker:".length);
  const s = await store(page);
  expect(s).toMatchObject({ preset: "worker-closeup", workerId: target, hovered: target, selected: null });
  await expect(page.getByTestId("ask-text")).toContainText(/bước kiểm soát/);
  await page.waitForTimeout(1600);
  await shot(page, "3-answer-approver");

  // Esc puts the card away and lifts the mark; the pill is back.
  await page.keyboard.press("Escape");
  await expect(card).toBeHidden();
  expect((await store(page)).hovered).toBeNull();
  await expect(page.getByTestId("command-pill")).toBeVisible();
  expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
});

test("Demo: a question not understood says so, suggests three, and the camera stays", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await enter(page, "/office");
  await expect(page.getByTestId("command-pill")).toBeVisible({ timeout: 30_000 });
  await heroAt60s(page);
  await askInBar(page, "Thời tiết Sài Gòn hôm nay thế nào?");
  const before = await store(page);
  const pos0 = await page.evaluate(() => [...window.__le_scene!.position]);
  await page.getByTestId("command-input").press("Enter");
  const card = page.getByTestId("ask-answer");
  await expect(card).toHaveAttribute("data-ask-kind", "unknown");
  await expect(card).toHaveAttribute("data-ask-target", "none");
  await expect(page.getByTestId("ask-text")).toContainText(/Chưa trả lời được câu này/);
  await expect(page.getByTestId("ask-suggestions").locator("button")).toHaveCount(3);
  await page.waitForTimeout(1500);
  expect((await store(page)).seq).toBe(before.seq);
  const pos1 = await page.evaluate(() => [...window.__le_scene!.position]);
  expect(Math.hypot(pos1[0] - pos0[0], pos1[1] - pos0[1], pos1[2] - pos0[2]), "the camera moved").toBeLessThan(0.05);
  await shot(page, "4-unknown");
  // A suggestion asks it.
  await page.getByTestId("ask-follow").first().click();
  await expect(card).toHaveAttribute("data-ask-kind", "slow");
});

test("Live (fake BFF, nothing returned): the bar only asks, every figure is N/A, and only GET goes out", async ({ page }) => {
  test.setTimeout(120_000);
  const methods: string[] = [];
  await page.route("**/bff/**", (route) => { methods.push(route.request().method()); return route.fulfill({ status: 503, body: "" }); });
  await page.setViewportSize({ width: 1440, height: 900 });
  await enter(page, "/office");
  await expect(page.getByTestId("command-pill")).toBeVisible({ timeout: 30_000 });
  await switchToLiveMode(page);
  // Live cannot give work, so the stage has no pill; asking opens from the "Thêm" menu, which says why it only asks.
  await expect(page.getByTestId("command-pill")).toHaveCount(0);
  await page.getByTestId("more-button").click();
  await expect(page.getByTestId("more-item-ask")).toContainText(/chỉ hỏi được|only ask/);
  await openFromMore(page, "ask");
  await expect(page.getByTestId("command-live-chip")).toBeVisible();
  await expect(page.getByTestId("command-input")).toHaveValue("");
  await expect(page.locator('[data-testid^="command-template-"]')).toHaveCount(0);
  await page.getByTestId("command-input").fill("Hôm nay xong bao nhiêu việc?");
  await page.getByTestId("command-input").press("Enter");
  const card = page.getByTestId("ask-answer");
  await expect(card).toHaveAttribute("data-ask-kind", "done-today");
  await expect(card).toHaveAttribute("data-provenance", "measured");
  await expect(page.getByTestId("ask-figure")).toHaveText("N/A");
  await expect(page.getByTestId("ask-text")).toContainText("N/A");
  await expect(page.getByTestId("ask-live")).toBeVisible(); // all N/A: tagged Live, never "measured"
  await expect(page.getByTestId("ask-measured")).toHaveCount(0);
  await expect(card).not.toContainText(/DEMO|Mô phỏng/);
  await shot(page, "5-live-na");
  // Words that are not a question: Live never gives work.
  await askInBar(page, "Đối soát toàn bộ hoá đơn tuần này");
  await expect(page.getByTestId("scenario-map")).toContainText(/chỉ hỏi được, không giao việc/);
  await page.getByTestId("command-start").click();
  await expect(card).toHaveAttribute("data-ask-kind", "unknown");
  await expect(page.getByTestId("ask-text")).toContainText(/chỉ hỏi được, không giao việc/);
  expect((await store(page)).phase).toBe("idle");
  await expect(page.getByTestId("mobilisation")).toBeHidden();
  await shot(page, "6-live-ask-only");
  expect(methods.length, "the Live adapter read nothing").toBeGreaterThan(0);
  expect([...new Set(methods)]).toEqual(["GET"]);
});
