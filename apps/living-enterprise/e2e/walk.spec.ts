/**
 * Walk lane (Stage 6B): first person in a real browser (SwiftShader). Enter walk mode from the dock,
 * hold the forward button, the camera moved and stayed clear of every obstacle, take the lift to floor 2,
 * walk to a team lead from the floor map, open their card with E, back to the overview.
 * Reads the DEV hooks `window.__le_walk` (src/scene/walk/walkPose.ts) and `window.__livingEnterpriseStore`.
 * At ~2 fps on SwiftShader the walk is slow in wall time (the step is capped at 0.1 s), hence the long polls.
 */
import { expect, test, type Page } from "@playwright/test";
import type { WalkPoseDebug } from "../src/scene/walk/walkPose";
import { collectErrors, enter } from "./helpers/shell";

const walk = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_walk ?? null)) as WalkPoseDebug | null);

test("walk mode: enter, walk, take the lift, talk to someone, back to the overview", async ({ page }) => {
  test.setTimeout(480_000);
  const errors = collectErrors(page);
  await enter(page, "/office", { display: "watch" });
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setAutoPilot(false));

  // Enter from the dock: the fly lands on the ground floor at eye height.
  await page.getByTestId("walk-enter").click();
  await expect.poll(async () => (await walk(page))?.phase, { timeout: 90_000 }).toBe("walking");
  await expect(page.getByTestId("walk-controls")).toBeVisible();
  await expect(page.getByTestId("walk-minimap")).toBeVisible();
  const start = (await walk(page))!;
  expect(start.floor).toBe(0);
  expect(start.position[1]).toBeGreaterThan(1.4);
  expect(start.position[1]).toBeLessThan(1.9);
  expect(start.obstacles).toBeGreaterThan(0);
  expect(start.inObstacle).toBe(false);

  // Hold "forward" on the pad: the walker moves, and is never inside anything on the way.
  const fwd = page.getByTestId("walk-pad-forward");
  const box = (await fwd.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  let inside = false;
  const t0 = Date.now();
  let moved = 0;
  while (Date.now() - t0 < 8_000) {
    const w = (await walk(page))!;
    inside ||= w.inObstacle;
    moved = Math.hypot(w.x - start.x, w.z - start.z);
    if (moved > 0.8) break;
    await page.waitForTimeout(250);
  }
  await page.mouse.up();
  expect(moved).toBeGreaterThan(0.3);
  expect(inside).toBe(false);

  // The lift to floor 2: walks to it, rides, steps out on floor 2 at that floor's eye height.
  await page.getByTestId("walk-floor-2").click();
  await expect.poll(async () => { const w = await walk(page); return w && w.floor === 2 && w.activity === "free"; }, { timeout: 150_000, intervals: [1000] }).toBe(true);
  const up = (await walk(page))!;
  expect(up.position[1]).toBeGreaterThan(9.2 + 1.4);
  expect(up.inObstacle).toBe(false);

  // A team lead's pin on the floor map (the one sitting nearest, to keep the SwiftShader walk short):
  // walk over to them, they are under the reticle, then E opens their card. Waits for the walk to have
  // arrived at them (`arrivedAt`), not for activity "free": that is also true before the rig has read
  // the request, and at ~2 fps the walk itself takes longer than any prompt poll.
  const pins = page.locator('[data-testid^="walk-pin-"]');
  await expect(pins.first()).toBeVisible();
  const ids = (await pins.evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")!.replace("walk-pin-", ""))));
  const id = await page.evaluate((ids) => {
    const s = window.__livingEnterpriseStore!.getState();
    const w = window.__le_walk!;
    const d = (i: string) => { const p = [...s.workers, ...s.humans].find((x) => x.id === i)!.workstation.position; return Math.hypot(p[0] - w.x, p[2] - w.z); };
    return [...ids].sort((a, b) => d(a) - d(b))[0];
  }, ids);
  await page.getByTestId(`walk-pin-${id}`).click();
  await expect.poll(async () => (await walk(page))?.arrivedAt ?? null, { timeout: 240_000, intervals: [1000] }).toBe(id);
  await expect.poll(async () => (await walk(page))?.prompt ?? null, { timeout: 30_000 }).toBe(id);
  const who = id;
  await expect(page.getByTestId("walk-prompt")).toBeVisible();
  await page.keyboard.press("e");
  await expect(page.locator(`[data-testid="worker-profile"][data-worker-id="${who}"]`)).toBeVisible({ timeout: 30_000 });
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("worker-profile")).toHaveCount(0, { timeout: 30_000 });

  // Back to the overview: the walk ends, the orbit camera has the executive overview.
  await page.getByTestId("walk-exit").click();
  await expect.poll(async () => (await walk(page))?.phase, { timeout: 90_000 }).toBe("idle");
  await expect(page.getByTestId("walk-enter")).toBeVisible();
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().camera.preset)).toBe("executive-overview");
  expect(errors).toEqual([]);
});
