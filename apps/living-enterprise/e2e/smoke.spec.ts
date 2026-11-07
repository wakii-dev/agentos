/**
 * Executive demo vertical slice — real browser, real dev server, Demo Mode (no backend).
 * WebGL runs on SwiftShader in headless Chromium (see playwright.config.ts launch args).
 * The layout assertions measure real geometry: that is what the full-bleed redesign is about, and
 * what jsdom cannot see (src/ui/shell/AppShell.test.tsx covers behaviour).
 * Split by subject (stage 6A): this file is the office, the full-bleed layout, names, the HUD, the
 * approval gate and the rail; smoke-reveal.spec.ts the Value Reveal; smoke-people.spec.ts people and teams.
 */
import { expect, test, type Page } from "@playwright/test";
import { box, collectErrors, dismissReveal, enter, expectKpisFit, expectNotClipped, overlaps, presetDisplay, VIEWPORTS } from "./helpers/shell";

test("office renders, intro can be skipped, the office comes alive, a worker can be selected", async ({ page }) => {
  test.setTimeout(240_000);
  const errors = collectErrors(page);
  await presetDisplay(page);
  await page.goto("/office");
  await expect(page.getByTestId("office-canvas").locator("canvas")).toBeVisible({ timeout: 30_000 });
  // The intro has the screen to itself: the chrome only arrives with "done". One atomic read, so
  // the intro ending by itself on a slow renderer cannot make this racy.
  await expect(page.getByTestId("skip-intro")).toBeVisible({ timeout: 60_000 });
  const during = await page.evaluate(() => ({
    intro: window.__livingEnterpriseStore!.getState().intro,
    chrome: getComputedStyle(document.querySelector('[data-testid="chrome"]')!).visibility,
  }));
  if (during.intro !== "done") expect(during.chrome).toBe("hidden");
  await page.getByTestId("skip-intro").dispatchEvent("click").catch(() => { /* it already ended by itself */ });
  // Generous: software rendering can block the page for many seconds on a single frame.
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().intro), { timeout: 60_000 }).toBe("done");
  await expect(page.getByTestId("kpi-bar")).toBeVisible({ timeout: 30_000 });
  // The stage is the point of the Living Office: its roster waits behind a labelled toggle.
  await expect(page.getByTestId("colleagues-panel")).toBeHidden();
  await expect(page.getByTestId("panel-toggle")).toBeVisible();
  // Autopilot: a few seconds after the intro the DEMO mission starts by itself and the HUD appears.
  await expect(page.getByTestId("mission-hud")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("timeline-status")).toHaveText(/Đang chạy|Running/);
  await expect(page.getByTestId("autopilot-chip")).toBeVisible();
  // Open the roster, select a row → profile drawer opens with tabs.
  await page.getByTestId("panel-toggle").click();
  await expect(page.getByTestId("colleagues-panel")).toBeVisible();
  const worker = await page.evaluate(() => {
    const w = window.__livingEnterpriseStore!.getState().workers[0];
    return { id: w.id, name: w.name };
  });
  await page.getByTestId(`colleague-${worker.id}`).getByRole("button", { name: /^(Mở hồ sơ|Open profile of) / }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText(worker.name);
  await expect(page.getByRole("tab", { name: /Kinh tế|Economy/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  // Nameplates are projected from the 3D scene onto the DOM layer.
  await expect(page.getByTestId("nameplate-layer").locator("[data-testid^=nameplate-]").first()).toBeAttached();
  expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
});

for (const viewport of VIEWPORTS) {
  test.describe(`full-bleed layout at ${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport });
    test.setTimeout(180_000);

    test("the canvas fills the viewport and the UI floats over it", async ({ page }) => {
      await enter(page, "/office");
      expect(await box(page.getByTestId("stage"))).toEqual({ x: 0, y: 0, ...viewport });
      expect(await box(page.getByTestId("office-canvas").locator("canvas"))).toEqual({ x: 0, y: 0, ...viewport });
      await expectKpisFit(page, viewport);

      // Clicks in the open stage reach the 3D layer, not an invisible overlay.
      const hit = await page.evaluate(({ width, height }) => {
        const el = document.elementFromPoint(width / 2, height / 2);
        return !!el?.closest('[data-testid="office-canvas"]');
      }, viewport);
      expect(hit).toBe(true);

      // Icon rail: compact, named, label on hover and on keyboard focus.
      const rail = await box(page.getByTestId("nav-rail"));
      expect(rail.width).toBeLessThanOrEqual(56);
      const link = page.getByRole("link", { name: /Hiệu suất|Performance/ });
      const tooltip = page.getByTestId("nav-tooltip-performance");
      await expect(tooltip).toHaveCSS("opacity", "0");
      await link.hover();
      await expect(tooltip).toHaveCSS("opacity", "1");

      // Header: two pills with the stage showing between them, not a full-width bar.
      const wordmark = await box(page.getByTestId("product-context"));
      const controls = await box(page.getByRole("button", { name: /Trình chiếu|Present/ }));
      expect(controls.x - (wordmark.x + wordmark.width), "no gap between the header pills").toBeGreaterThan(60);
      await expectNotClipped(page.getByTestId("product-context"));
    });

    test("the panel opens per view, closes without stranding it, and nothing collides", async ({ page }) => {
      await enter(page, "/office");
      await expect(page.getByTestId("right-panel")).toBeHidden();

      await page.getByRole("link", { name: /Kinh tế nhân lực số|Workforce Economy/ }).click();
      const panel = page.getByTestId("right-panel");
      await expect(panel).toBeVisible();
      await expect(panel.getByTestId("economy-panel")).toBeVisible();
      await expect(page.getByTestId("context-panel")).toHaveAttribute("data-open", "true");
      await expect.poll(async () => (await box(panel)).x, { timeout: 30_000 }).toBe(viewport.width - 12 - 400);
      const open = await box(panel);
      expect(open.width).toBe(400);
      expect(open.x + open.width).toBeLessThanOrEqual(viewport.width);

      const kpi = await box(page.getByTestId("kpi-bar"));
      const toggle = await box(page.getByTestId("panel-toggle"));
      const timeline = await box(page.getByTestId("timeline-bar"));
      expect(overlaps(kpi, open), "KPI strip under the panel").toBe(false);
      expect(overlaps(kpi, toggle), "KPI strip under the toggle").toBe(false);
      expect(overlaps(open, timeline), "panel over the timeline").toBe(false);
      await expectKpisFit(page, viewport);

      // Closing leaves the view usable: same URL, chrome intact, the way back labelled and on screen.
      await page.getByTestId("panel-toggle").click();
      // It slides out first; on software rendering a 240 ms slide can take many seconds.
      await expect(panel).toBeHidden({ timeout: 30_000 });
      expect(new URL(page.url()).pathname).toBe("/economy");
      await expect(page.getByTestId("kpi-bar")).toBeVisible();
      const closed = page.getByTestId("panel-toggle");
      await expect(closed).toContainText(/Kinh tế nhân lực số|Workforce Economy/);
      // A whole pill inside the viewport, not a tab cut by its edge (the review read it as clipped).
      const closedBox = await box(closed);
      expect(closedBox.x + closedBox.width).toBeLessThanOrEqual(viewport.width - 8);
      expect(await closed.evaluate((el) => getComputedStyle(el).borderTopRightRadius)).not.toBe("0px");
      await closed.click();
      await expect(panel).toBeVisible();

      // Long content says so: a fade + chevron while there is more, none at the very end. The full
      // roster overflows at both sizes; whether Economy does depends on what its sections show.
      await page.getByRole("link", { name: /^(Đồng nghiệp|Colleagues)$/ }).click();
      await expect(panel.getByTestId("colleagues-panel")).toBeVisible();
      const scroller = panel.locator("[data-more-below]");
      await expect(scroller).toHaveAttribute("data-more-below", "true");
      await expect(panel.getByTestId("scroll-more")).toBeVisible();
      expect(await scroller.evaluate((el) => getComputedStyle(el).maskImage)).toContain("linear-gradient");
      await scroller.evaluate((el) => { el.scrollTop = el.scrollHeight; });
      await expect(scroller).toHaveAttribute("data-more-below", "false");
      await expect(panel.getByTestId("scroll-more")).toBeHidden();
    });

    test("the roster and the drawer fit, in both languages", async ({ page }) => {
      await enter(page, "/colleagues");
      for (const locale of ["vi", "en"]) {
        await page.getByRole("button", { name: locale, exact: true }).click();
        await expectKpisFit(page, viewport);
        const filters = page.getByTestId("roster-filters");
        await expectNotClipped(filters);
        const tops = await filters.locator("button, select").evaluateAll((els) => els.map((el) => el.getBoundingClientRect().top));
        expect(tops.length).toBeGreaterThanOrEqual(4);
        expect(Math.max(...tops) - Math.min(...tops), "filter chips wrapped").toBeLessThanOrEqual(1);
      }
      await page.getByRole("button", { name: "vi", exact: true }).click();

      // A worker's row: the roster leads with people now, and their card has no tabs.
      await page.locator('[data-testid^="colleague-w"]').first().getByRole("button", { name: /^Mở hồ sơ/ }).click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      const surface = page.getByRole("complementary", { name: "Hồ sơ nhân viên số" });
      // The drawer slides in: measure where it lands, not where it is mid-flight.
      await expect.poll(async () => (await box(surface)).x, { timeout: 30_000 }).toBe(viewport.width - 12 - 440);
      // One surface at a time: the panel is not left showing around the drawer.
      await expect(page.getByTestId("right-panel")).toBeHidden({ timeout: 5_000 });
      const drawer = await box(surface);
      const timeline = await box(page.getByTestId("timeline-bar"));
      expect(drawer.width).toBe(440);
      expect(overlaps(drawer, timeline), "drawer over the timeline").toBe(false);
      for (const [tab, testId] of [["Tổng quan", "overview"], ["Hoạt động", "activity"], ["Năng suất", "productivity"], ["Kinh tế", "economy"], ["Lịch sử", "history"]]) {
        await dialog.getByRole("tab", { name: tab }).click();
        const content = dialog.getByTestId(`profile-tab-${testId}`);
        await expect(content).toBeVisible();
        // Scrolling is the only way content may leave the drawer: nothing wider than it.
        await expectNotClipped(content);
      }
      await page.keyboard.press("Escape");
      await expect(dialog).toBeHidden();
      await expect(page.getByTestId("right-panel")).toBeVisible();
    });

    test("the timeline stays slim, status and time on one line, the running step on top", async ({ page }) => {
      await enter(page, "/office");
      const bar = await box(page.getByTestId("timeline-bar"));
      expect(bar.height).toBeLessThanOrEqual(98);
      // The attract loop may or may not have started by now: set the state instead of toggling it.
      await page.evaluate(() => {
        const s = window.__livingEnterpriseStore!.getState();
        if (s.playback !== "running") s.resume();
      });
      await expect(page.getByTestId("timeline-status")).toHaveText(/Đang chạy|Running/);
      expect((await box(page.getByTestId("timeline-status"))).height, "status pill wrapped").toBeLessThanOrEqual(24);
      expect((await box(page.getByTestId("clock"))).height, "time wrapped").toBeLessThanOrEqual(20);

      await page.evaluate(() => {
        const s = window.__livingEnterpriseStore!.getState();
        s.pause();
        const mission = s.missions.find((m) => m.id === s.missionId)!;
        for (const ev of mission.events) {
          s.seek(ev.t);
          const steps = window.__livingEnterpriseStore!.getState().snapshot.steps;
          const statuses = mission.steps.map((x) => steps[x.id].status);
          if (statuses.includes("running") && statuses.includes("succeeded")) return;
        }
        throw new Error("no moment with a finished and a running step");
      });

      // Measured, not by class name: the bug was a running chip dimmer than the finished ones.
      const style = (el: Element) => {
        const c = getComputedStyle(el);
        const [r, g, b, a = 1] = c.backgroundColor.match(/[\d.]+/g)!.map(Number);
        return { opacity: Number(c.opacity), brightness: (0.2126 * r + 0.7152 * g + 0.0722 * b) * a };
      };
      const running = await page.locator('[data-step-status="running"]').first().evaluate(style);
      const finished = await page.locator('[data-step-status="succeeded"]').first().evaluate(style);
      expect(running.opacity).toBe(1);
      expect(running.brightness).toBeGreaterThan(finished.brightness + 50);
    });
  });
}

/** Rectangles of the HUD and of every worker on a running step, as they are on screen right now. */
async function hudCoversActiveWorker(page: Page): Promise<string | null> {
  return page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const mission = s.missions.find((m) => m.id === s.missionId)!;
    const hud = document.querySelector('[data-testid="mission-hud"]')?.getBoundingClientRect();
    if (!hud) return null;
    for (const step of mission.steps) {
      const status = s.snapshot.steps[step.id].status;
      if (status !== "running" && status !== "awaiting_approval") continue;
      const plate = document.querySelector(`[data-testid="nameplate-${step.workerId}"]`)?.getBoundingClientRect();
      if (!plate || plate.width === 0) continue;
      if (plate.left < hud.right && hud.left < plate.right && plate.top < hud.bottom && hud.top < plate.bottom) return step.workerId;
    }
    return null;
  });
}

test("long worker names clip nothing, in any mission, in either language", async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 720 });
  await enter(page, "/office");
  // The realistic worst case, independent of when the re-themed roster lands.
  const missions = await page.evaluate(() => {
    const store = window.__livingEnterpriseStore!;
    const names = ["An Điều Tra Đơn Hàng Thanh Toán", "An Đối Soát Công Nợ Nhà Cung Cấp", "An Tổng Hợp Báo Cáo Doanh Thu Chuỗi", "An Giám Sát Tồn Kho Liên Cửa Hàng"];
    store.setState({ workers: store.getState().workers.map((w, i) => ({ ...w, name: names[i % names.length] })) });
    return store.getState().missions.map((m) => ({
      id: m.id,
      firstStart: m.events.find((e) => e.type === "step.started")!.t,
      longest: m.events.reduce((best, e) => {
        const len = e.type === "output" ? e.text.vi.length : 0;
        return len > best.len ? { t: e.t, len } : best;
      }, { t: 0, len: 0 }).t,
    }));
  });
  await page.getByTestId("panel-toggle").click();
  await expect.poll(async () => (await box(page.getByTestId("right-panel"))).x, { timeout: 30_000 }).toBe(1280 - 12 - 400);
  const bar = await box(page.getByTestId("timeline-bar"));

  for (const locale of ["vi", "en"]) {
    await page.getByRole("button", { name: locale, exact: true }).click();
    for (const m of missions) {
      await page.evaluate(({ id, t }) => {
        const s = window.__livingEnterpriseStore!.getState();
        s.selectMission(id);
        window.__livingEnterpriseStore!.getState().seek(t + 1000);
      }, { id: m.id, t: m.firstStart });
      // The first step running is the widest the strip gets: the running chip names its worker.
      await expect(page.locator('[data-step-status="running"]').first()).toBeVisible();
      await expectNotClipped(page.getByTestId("step-strip-scroller"));
      // A wrapped chip name must still fit its chip: two lines at most, nothing cut.
      const cut = await page.getByTestId("step-strip").locator("button").evaluateAll((els) => els.filter((el) => el.scrollHeight > el.clientHeight + 1).map((el) => el.textContent));
      expect(cut, "step names cut inside their chips").toEqual([]);

      // ...and at the end, when every chip carries a check as well.
      await page.evaluate((id) => {
        const s = window.__livingEnterpriseStore!.getState();
        s.seek(s.missions.find((x) => x.id === id)!.durationMs);
      }, m.id);
      await expect(page.locator('[data-step-status="running"]')).toHaveCount(0);
      await expectNotClipped(page.getByTestId("step-strip-scroller"));
      // The end of the script decides the reveal and then the HUD: value only when every step finished,
      // otherwise it says stop. The reveal has the stage first; Tiếp tục settles it into the record.
      const ended = await page.evaluate(() => {
        const s = window.__livingEnterpriseStore!.getState();
        const m = s.missions.find((x) => x.id === s.missionId)!;
        return { complete: s.snapshot.completedSteps === m.steps.length && s.snapshot.failedSteps === 0 };
      });
      await expect(page.getByTestId("value-reveal")).toHaveAttribute("data-phase", ended.complete ? "completed" : "stopped");
      await expectNotClipped(page.getByTestId("reveal-title"));
      await dismissReveal(page);
      if (ended.complete) await expect(page.getByTestId("mission-hud-stopped")).toBeHidden();
      else {
        await expect(page.getByTestId("mission-hud-stopped")).toBeVisible();
        await expect(page.getByTestId("mission-hud-value")).toBeHidden();
      }

      // The pill agrees with how the script ended.
      await expect(page.getByTestId("timeline-status")).toHaveText(ended.complete ? /Hoàn tất|Completed/ : /Đã dừng|Stopped/);

      await page.evaluate((t) => window.__livingEnterpriseStore!.getState().seek(t + 1000), m.longest);
      const caption = page.getByTestId("activity-ticker");
      await expect(caption).toBeVisible();
      await expectNotClipped(caption);
      // It is a line of the bar: it cannot land on a person's tag or a plinth.
      const c = await box(caption);
      expect(c.y, "caption left the bar").toBeGreaterThanOrEqual(bar.y);
      expect(c.y + c.height, "caption left the bar").toBeLessThanOrEqual(bar.y + bar.height);
    }
  }
  await page.getByRole("button", { name: "vi", exact: true }).click();

  // Roster and drawer: the whole name is on screen, wrapped if it must, never cut.
  await page.getByRole("link", { name: /^(Đồng nghiệp|Colleagues)$/ }).click();
  const rows = page.getByTestId("colleague-name");
  await expect(rows.first()).toBeVisible();
  for (const row of await rows.all()) await expectNotClipped(row);
  await page.locator('[data-testid^="colleague-w"]').first().getByRole("button", { name: /^Mở hồ sơ/ }).click();
  const heading = page.getByRole("dialog").getByRole("heading", { level: 2 });
  await expect(heading).toHaveText(/^An /);
  await expectNotClipped(heading);
  const filters = page.getByTestId("roster-filters");
  await expectNotClipped(filters);
});

test("the HUD never hides the active worker and does not repeat the timeline", async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 720 });
  await enter(page, "/office");
  const hud = page.getByTestId("mission-hud");
  await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    if (s.playback !== "running") s.resume();
  });
  await expect(hud).toBeVisible();
  const title = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    return s.missions.find((m) => m.id === s.missionId)!.title.vi;
  });
  await expect(hud).not.toContainText(title);
  await expect(hud).not.toContainText(/Đang chạy|Running/);
  await expect(hud.getByRole("progressbar")).toHaveCount(0);
  const size = await box(hud);
  expect(size.width).toBeLessThanOrEqual(300);
  expect(size.height).toBeLessThanOrEqual(90);

  // Every step of the mission from the overview, then again from the camera that is closest to them.
  const starts = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const mission = s.missions.find((m) => m.id === s.missionId)!;
    return mission.events.filter((e) => e.type === "step.started").map((e) => e.t);
  });
  for (const preset of ["executive-overview", "eye-level"] as const) {
    await page.getByRole("combobox", { name: /Góc nhìn camera|Camera preset/ }).selectOption(preset);
    for (const t of starts) {
      await page.evaluate((at) => window.__livingEnterpriseStore!.getState().seek(at + 1000), t);
      await expect.poll(() => hudCoversActiveWorker(page), { timeout: 15_000, message: `${preset} at t=${t}` }).toBeNull();
    }
  }
});

test("an executive-started mission stops at the approval gate, and Duyệt continues it", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/mission");
  const gate = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const m = s.missions.find((x) => x.events.some((e) => e.type === "approval.decided"))!;
    const requested = m.events.find((e) => e.type === "approval.requested")!;
    const decided = m.events.find((e) => e.type === "approval.decided" && "stepId" in requested && e.stepId === requested.stepId)!;
    s.selectMission(m.id);
    return { requestedAt: requested.t, decidedAt: decided.t };
  });
  const tMs = () => page.evaluate(() => window.__livingEnterpriseStore!.getState().tMs);

  await page.getByTestId("start-mission").click();
  // Jump to the request: scrubbing is not held, only playing through the decision is.
  await page.evaluate((t) => window.__livingEnterpriseStore!.getState().seek(t), gate.requestedAt);
  const approve = page.getByTestId("approve-step");
  await expect(approve).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("approval-title")).not.toBeEmpty();
  await expect(page.getByTestId("approval-asker")).not.toBeEmpty();
  await expect(page.getByTestId("approval-risk")).toBeVisible();

  // It reaches the gate and stays there, and the UI says why the clock has stopped.
  await expect(page.getByTestId("approval-waiting")).toHaveText(/Đang chờ anh\/chị quyết định|Waiting for your decision/, { timeout: 90_000 });
  await expect(page.getByTestId("timeline-status")).toHaveText(/Chờ duyệt|Awaiting approval/);
  expect(await tMs()).toBe(gate.decidedAt - 1);
  await page.waitForTimeout(2000);
  expect(await tMs(), "the mission moved past the gate without a decision").toBe(gate.decidedAt - 1);

  await approve.click({ timeout: 30_000 });
  await expect.poll(tMs, { timeout: 60_000 }).toBeGreaterThan(gate.decidedAt);
  await expect(page.locator('[data-step-status="awaiting_approval"]')).toHaveCount(0);
  await expect(page.getByTestId("approval-card")).toBeHidden();
  await expect(page.getByTestId("timeline-status")).not.toHaveText(/Chờ duyệt|Awaiting approval/);
});

test("every view is reachable from the rail, and presentation plays around the chrome", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/time-travel", { demoLabels: true });
  await expect(page.getByTestId("time-travel-panel")).toBeVisible();
  await page.getByRole("link", { name: /Kinh tế nhân lực số|Workforce Economy/ }).click();
  await expect(page.getByTestId("economy-panel")).toBeVisible();
  await expect(page.getByTestId("demo-badge").first()).toBeVisible();
  await page.getByRole("link", { name: /Phân tích token|Token Intelligence/ }).click();
  await expect(page.getByTestId("token-intelligence-panel").locator("svg").first()).toBeVisible();
  await page.getByRole("link", { name: /Phối hợp trực tiếp|Live Collaboration/ }).click();
  await expect(page.getByTestId("workflow-dag")).toBeVisible();
  // A KPI tile opens the panel behind its number.
  await page.getByTestId("kpi-hours").click();
  await expect(page.getByTestId("performance-panel")).toBeVisible();

  await page.getByRole("button", { name: /Trình chiếu|Present/ }).first().click();
  await expect(page.getByTestId("presentation-mode")).toBeVisible();
  // The opening scene replays the intro: its skip control gives way to the presentation's own bar.
  await expect(page.getByTestId("skip-intro")).toBeHidden();
  await page.getByTestId("presentation-next").click();
  await page.getByTestId("presentation-next").click();
  await expect(page.getByTestId("presentation-mode")).toBeVisible();
  await expect(page.getByTestId("mission-progress")).toBeVisible({ timeout: 15_000 });
  // The shell stays readable while the show plays: the card sits in the free area beside it.
  await expect(page.getByTestId("kpi-bar")).toBeVisible();
  await expect(page.getByTestId("timeline-bar")).toBeVisible();
  await expect.poll(async () => {
    const card = await box(page.getByTestId("presentation-chrome"));
    const pieces = await Promise.all(["kpi-bar", "timeline-bar", "right-panel", "nav-rail"].map((id) => box(page.getByTestId(id))));
    return pieces.filter((p) => overlaps(card, p)).length;
  }, { timeout: 10_000 }).toBe(0);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("presentation-mode")).toBeHidden();
});
