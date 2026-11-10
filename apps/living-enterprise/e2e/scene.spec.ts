/**
 * Scene lane (Stage 4, packets Stage 5): visible coordination in a real browser on SwiftShader. Work packets,
 * the follow-workflow camera, the team pods at the default and top-down views, the rewind path's
 * brightness, and the in-person vs call share measured from a real run of the store.
 * Reads the DEV hooks `window.__livingEnterpriseStore` and `window.__le_scene` (src/scene/sceneDebug.ts).
 * Captures go to test-results/scene/ (gitignored) and are listed in the Stage 4 scene handoff.
 */
import { expect, test } from "@playwright/test";
import {
  capture,
  collectErrors,
  enter,
  scene,
  seatOf,
  dist2,
  centreBrightness,
  heroTimes,
  seekTo,
  settled,
  followMarker,
  floorMarks,
  barsNow,
  ndc,
  appConstants,
  rugsOf,
  rugsOffScreen,
  podCount,
  packets,
  onRoute,
  missionLinks,
  podsOnDefaultFloor,
  framesLater,
} from "./helpers/scene";

test.describe("visible coordination", () => {
  test.setTimeout(300_000);

  test("work packets show who hands work to whom, and the follow-workflow camera stays on the work", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.selectMission(id); s.reset(); }, hero.id);
    // Default camera, nothing running: no mission packet because no handoff is live, not because of a toggle.
    const idle = await scene(page);
    expect(idle.streams).toBe(0);
    expect(idle.preset).toBe("executive-overview");
    await capture(page, "default-view");

    // The executive starts the mission and the command slice's contract sets the follow preset.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    await expect.poll(() => scene(page).then((d) => d.preset)).toBe("follow-workflow");

    // A handoff moment, the packet still travelling: it is drawn and the camera holds both ends.
    await seekTo(page, hero.handoff.t + 3000);
    await expect.poll(() => scene(page), { timeout: 30_000 }).toMatchObject({ streams: 1, following: true, shot: `handoff|${hero.handoff.from}|${hero.handoff.to}` });
    const from = await seatOf(page, hero.handoff.from);
    const to = await seatOf(page, hero.handoff.to);
    const mid = [(from[0] + to[0]) / 2, 0, (from[2] + to[2]) / 2];
    await expect.poll(async () => dist2((await scene(page)).target, mid), { timeout: 30_000 }).toBeLessThan(dist2(from, to) / 2 + 2);
    // Both nameplates are up at the two ends, so the viewer can read who hands to whom, and neither
    // end is behind a column (the two-shot refuses such a spot; a hidden end would be a tag over nothing).
    await expect(page.getByTestId(`nameplate-${hero.handoff.from}`)).toBeVisible();
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toBeVisible();
    const atHandoff = await scene(page);
    expect(atHandoff.hidden).not.toContain(hero.handoff.from);
    expect(atHandoff.hidden).not.toContain(hero.handoff.to);
    // The beat has a subject: the receiver stands in the follow pool and carries the bright tag.
    expect(atHandoff.subject).toBe(hero.handoff.to);
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toHaveAttribute("data-follow", "true");
    const marker = await followMarker(page);
    expect(marker.visible).toBe(true);
    expect(dist2([marker.x, 0, marker.z], to)).toBeLessThan(1.5);
    await settled(page);
    await capture(page, "live-handoff");
    // The work packet: one card on its way, on an aisle route from the sender's monitor to the
    // receiver's, on screen, and moving forward along that route (it has a direction).
    const flight = await packets(page);
    expect(flight.mission).toBeGreaterThanOrEqual(1);
    expect(flight.routeKey).toMatch(new RegExp(`^${hero.handoff.from}>${hero.handoff.to}#`));
    const route = flight.route!;
    expect(route.length, "an aisle route, not a straight line").toBeGreaterThanOrEqual(3);
    expect(dist2([route[0][0], 0, route[0][1]], from)).toBeLessThan(1.5);
    expect(dist2([route[route.length - 1][0], 0, route[route.length - 1][1]], to)).toBeLessThan(1.5);
    const card = flight.positions[flight.keys.indexOf(flight.routeKey!)];
    expect(card, "the packet the camera rides with is drawn").toBeDefined();
    const first = onRoute(route, card[0], card[2]);
    expect(first.off, "the card is on its route").toBeLessThan(0.3);
    const [onScreen] = await ndc(page, [card]);
    expect(Math.abs(onScreen[0]), "the packet is in frame").toBeLessThan(1);
    expect(Math.abs(onScreen[1]), "the packet is in frame").toBeLessThan(1);
    await seekTo(page, hero.handoff.t + 5000);
    await framesLater(page, 2);
    const later = await packets(page);
    const card2 = later.positions[later.keys.indexOf(flight.routeKey!)];
    expect(onRoute(route, card2[0], card2[2]).along, "the packet moves from sender to receiver").toBeGreaterThan(first.along + 0.5);
    console.log(`packet at ${first.along.toFixed(1)} m then ${onRoute(route, card2[0], card2[2]).along.toFixed(1)} m of a ${route.length}-point route`);
    // The toggle turns packets off, and back on.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().toggle("showLinks"));
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);
    await expect.poll(() => packets(page).then((d) => d.count), { timeout: 30_000 }).toBe(0);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().toggle("showLinks"));

    // The packet docks: the receiver's plate flashes and the camera settles on them, within a few metres.
    await seekTo(page, hero.handoff.t + 9000);
    await expect.poll(() => scene(page), { timeout: 30_000 }).toMatchObject({ streams: 1, shot: `worker|${hero.handoff.to}`, subject: hero.handoff.to });
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toHaveAttribute("data-landing", "true");
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toHaveAttribute("data-follow", "true");
    await expect.poll(async () => dist2((await scene(page)).target, to), { timeout: 30_000 }).toBeLessThan(4.5);
    await settled(page);
    await capture(page, "landed-on-receiver");

    // Once the handoff is over nothing is drawn: never a static web of lines.
    await seekTo(page, hero.handoff.t + 25_000);
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);

    // The approval gate: the approver is the subject.
    await seekTo(page, hero.approval.t + 2000);
    await expect.poll(() => scene(page).then((d) => d.shot), { timeout: 30_000 }).toMatch(/^approval\|/);
    if (hero.approval.approver) {
      const approver = await seatOf(page, hero.approval.approver);
      await expect.poll(async () => dist2((await scene(page)).target, approver), { timeout: 30_000 }).toBeLessThan(6);
    }
    await settled(page);
    await capture(page, "approval-gate");

    // Mission completed: the camera rises to a wide shot of the whole floor for the Value Reveal.
    await seekTo(page, hero.durationMs);
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().playback)).toBe("finished");
    await expect.poll(() => scene(page).then((d) => d.shot), { timeout: 30_000 }).toBe("done");
    await expect.poll(() => scene(page).then((d) => d.position[1]), { timeout: 45_000 }).toBeGreaterThan(14);
    await settled(page);
    await capture(page, "mission-completed-wide");

    // Any other preset ends follow mode.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("isometric"));
    await expect.poll(() => scene(page), { timeout: 30_000 }).toMatchObject({ preset: "isometric", following: false });
    await settled(page);
    await capture(page, "top-down-pods");
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });

  test("a packet is never sent by a person, and the toggle turns packets off", async ({ page }) => {
    await enter(page);
    const human = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      const m = s.missions[0];
      const people = new Set(s.humans.map((h) => h.id));
      const e = m.events.find((x) => x.type === "handoff" && people.has(x.from));
      if (!e || e.type !== "handoff") throw new Error("no handoff from a person in the hero mission");
      s.selectMission(m.id);
      s.startMission(m.id);
      s.pause();
      return e.t;
    });
    await seekTo(page, human + 3000);
    // Ambient traffic may be live too: count the mission's own links from the store.
    await expect.poll(() => missionLinks(page), { timeout: 30_000 }).toBe(1);
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);
    const digital = await heroTimes(page);
    await seekTo(page, digital.handoff.t + 3000);
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(1);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().toggle("showLinks"));
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);
  });
});

test.describe("team pods", () => {
  test.setTimeout(240_000);

  test("one pod per person, each digital worker beside its lead, every banner of the default floor readable from the default camera", async ({ page }) => {
    await enter(page);
    // Banners are a display layer, off in the calm default preset "watch" (Stage 6B HUD): the executive's preset shows them.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
    const { podReachM } = await appConstants(page);
    const pods = await page.evaluate((reach) => {
      const s = window.__livingEnterpriseStore!.getState();
      const leads = new Map(s.humans.map((h) => [h.id, h]));
      const far: string[] = [];
      for (const w of s.workers) {
        const lead = w.supervisorId ? leads.get(w.supervisorId) : undefined;
        if (!lead) { far.push(`${w.id}: no lead`); continue; }
        const d = Math.hypot(w.workstation.position[0] - lead.workstation.position[0], w.workstation.position[2] - lead.workstation.position[2]);
        if (d > reach) far.push(`${w.id} is ${d.toFixed(1)} m from ${lead.id}`);
      }
      const ams = s.workers.find((w) => w.id === "w_coordinator");
      const rugs = window.__livingEnterpriseScene?.getObjectByName("pods")?.children.length ?? -1;
      // Leads: people with a team (the front desk at reception leads nobody).
      return { far, leads: [...leads.keys()].filter((id) => s.workers.some((w) => w.supervisorId === id)).length, amsLead: ams?.supervisorId, rugs };
    }, podReachM);
    const n = await podCount(page);
    expect(n).toBeGreaterThan(0);
    expect(pods.far).toEqual([]);
    expect(pods.leads).toBe(n);
    expect(pods.amsLead).toBe("h_ams_lead");
    expect(pods.rugs).toBe(n);
    const banners = page.locator("[data-testid^=pod-banner-]");
    await expect(banners).toHaveCount(n);
    const vp = page.viewportSize()!;
    const onShow = await podsOnDefaultFloor(page);
    expect(onShow.length).toBeGreaterThan(0);
    // final-look (the default camera frames one hero group at the reference's size, defaultFrame.test.ts): the hero and
    // backdrop pods' banners must show; the floor's other pods, at the frame's edges, show theirs when they fit.
    const { heroPods: mustShow, backdropPods } = await appConstants(page);
    const must = new Set([...mustShow, ...backdropPods]);
    const boxes: { x: number; y: number; width: number; height: number }[] = [];
    for (const id of onShow) {
      const b = page.getByTestId(`pod-banner-${id}`);
      if (must.has(id)) await expect(b).toBeVisible({ timeout: 30_000 });
      else if (!(await b.isVisible())) continue;
      const box = await b.boundingBox();
      expect(box, `banner ${id} has a box`).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(vp.width);
      expect(box!.height, "banner text height readable").toBeGreaterThanOrEqual(30);
      boxes.push(box!);
    }
    // Banners never stack on one another: a banner under another is two unreadable banners.
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      const overlap = a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
      expect(overlap, `banners ${i} and ${j} overlap`).toBe(false);
    }
    await capture(page, "pods-default");
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("isometric"));
    await expect.poll(() => scene(page).then((d) => d.position[1]), { timeout: 45_000 }).toBeGreaterThan(15);
    await capture(page, "pods-isometric");
  });

  for (const vp of [{ width: 1440, height: 900 }, { width: 1280, height: 720 }]) {
    test(`at ${vp.width}×${vp.height} no pod banner sits on the header band, the KPI strip or any floating UI`, async ({ page }) => {
      await page.setViewportSize(vp);
      await enter(page);
      // The executive's view shows the banners with the KPI strip and the team strip (display preset "lead").
      await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
      const chromeIds = ["top-band", "header", "kpi-bar", "pod-strip", "panel-toggle", "timeline-bar", "nav-rail"];
      const hitsNow = () => page.evaluate((ids) => {
        const rects = ids.flatMap((id) => {
          const el = document.querySelector(`[data-testid="${id}"]`);
          const r = el?.getBoundingClientRect();
          return r && r.width > 0 && r.height > 0 ? [{ id, r }] : [];
        });
        const hits: string[] = [];
        let shown = 0;
        for (const el of document.querySelectorAll<HTMLElement>('[data-testid^="pod-banner-"]')) {
          if (getComputedStyle(el).visibility !== "visible") continue;
          shown++;
          const b = el.getBoundingClientRect();
          for (const { id, r } of rects) if (b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top) hits.push(`${el.dataset.testid} on ${id}`);
        }
        return { shown, hits };
      }, chromeIds);
      await expect.poll(async () => (await hitsNow()).shown, { timeout: 30_000 }).toBeGreaterThan(0);
      for (let i = 0; i < 3; i++) {
        await page.waitForTimeout(1_500);
        const { hits } = await hitsNow();
        expect(hits).toEqual([]);
      }
    });
  }
});

test.describe("rewind path", () => {
  test.setTimeout(300_000);

  test("no black frame while scrubbing backwards, jumping to start, switching missions, with reduced motion, on the degraded tier", async ({ page }) => {
    await enter(page);
    const tier = await page.getByTestId("office-canvas").getAttribute("data-render-tier");
    const readings: { what: string; brightness: number }[] = [];
    const read = async (what: string) => { readings.push({ what, brightness: await centreBrightness(page) }); };
    const ids = await page.evaluate(() => window.__livingEnterpriseStore!.getState().missions.map((m) => ({ id: m.id, durationMs: m.durationMs })));
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.setSpeed(16); }, ids[0].id);
    await page.waitForTimeout(1500);
    await read("running");
    // Scrub backwards during a running mission, in steps.
    for (const t of [400_000, 300_000, 200_000, 100_000, 50_000]) { await seekTo(page, t); await read(`scrub back to ${t / 1000}s`); }
    await seekTo(page, 0);
    await read("jump to start");
    // Switch missions mid-run.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.setSpeed(16); }, ids[1].id);
    await page.waitForTimeout(800);
    await read("switched mission");
    await seekTo(page, ids[1].durationMs);
    await read("finished");
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().reset());
    await read("reset to idle");
    // Reduced motion: camera cuts instead of tweens.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.setReducedMotion(true); s.startMission(id); s.setCameraPreset("follow-workflow"); }, ids[2].id);
    await page.waitForTimeout(800);
    await read("reduced motion, follow");
    for (const t of [250_000, 120_000, 0]) { await seekTo(page, t); await read(`reduced motion scrub to ${t / 1000}s`); }
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setReducedMotion(false));
    console.log(`render tier: ${tier}; readings: ${JSON.stringify(readings)}`);
    const dark = readings.filter((r) => r.brightness < 6);
    expect(dark, "a black frame on the rewind path").toEqual([]);
  });
});

test.describe("how work changes hands", () => {
  test.setTimeout(300_000);

  test("in-person vs call share per mission, measured over a full cycle of the store", async ({ page }) => {
    await enter(page);
    const shares = await page.evaluate(() => {
      const store = window.__livingEnterpriseStore!;
      const out: Record<string, Record<string, number>> = {};
      for (const m of store.getState().missions) {
        store.getState().selectMission(m.id);
        store.getState().startMission(m.id);
        store.getState().pause();
        // One full cycle, second by second: the telemetry tallies every encounter the office shows.
        for (let t = 0; t <= m.durationMs; t += 1000) store.getState().seek(t);
        const tally: Record<string, number> = {};
        for (const kind of Object.values(window.__le_scene!.seen)) tally[kind] = (tally[kind] ?? 0) + 1;
        out[m.id] = tally;
      }
      return out;
    });
    let inPerson = 0;
    let remote = 0;
    // KINDS (2026-11-08, premise change, coordinator decision 2): an automation worker never leaves its desk (it
    // sits on its chair, led-figures), so its handoffs are packets. A packet is a direct handoff, not a call: counted with in person.
    for (const [id, tally] of Object.entries(shares)) {
      const walk = (tally.walk ?? 0) + (tally.meet ?? 0) + (tally.packet ?? 0);
      const call = (tally.call ?? 0) + (tally.brief ?? 0);
      inPerson += walk;
      remote += call;
      console.log(`${id}: in person or packet ${walk} (walk ${tally.walk ?? 0}, meet ${tally.meet ?? 0}, packet ${tally.packet ?? 0}) · remote ${call} (call ${tally.call ?? 0}, brief ${tally.brief ?? 0})`);
      expect(walk + call, `${id} shows encounters`).toBeGreaterThan(0);
    }
    console.log(`all missions: in person ${inPerson} / ${inPerson + remote} = ${((100 * inPerson) / (inPerson + remote)).toFixed(0)}%`);
    expect(inPerson / (inPerson + remote)).toBeGreaterThanOrEqual(0.4);
  });
});

test.describe("round 2: the default view, the markers, the speech bubbles", () => {
  test.setTimeout(300_000);

  // Stage 6B premise (coordinator-approved option A): the default camera holds the pods of its own floor;
  // the other floors are under its slab, their banners hidden, and the tower in section shows them all
  // (round 3 below). Rugs are read in world space: each pod's group stands on its floor.
  test("with the attract loop running, the default camera still holds every pod of its floor 20 s after the intro", async ({ page }) => {
    await enter(page, { attract: true });
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
    const { overview: OVERVIEW_POSITION, defaultFloor, heroPods: heroIds, backdropPods } = await appConstants(page);
    const n = await podCount(page);
    // The attract loop is on: a mission plays by itself. The camera must not go anywhere for it.
    await expect.poll(() => page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return { auto: s.autoPilot, playback: s.playback }; }), { timeout: 60_000 }).toMatchObject({ auto: true, playback: "running" });
    await page.waitForTimeout(20_000);
    const d = await scene(page);
    expect(d.preset).toBe("executive-overview");
    expect(d.following).toBe(false);
    expect(d.subject).toBeNull();
    expect(Math.hypot(d.position[0] - OVERVIEW_POSITION[0], d.position[1] - OVERVIEW_POSITION[1], d.position[2] - OVERVIEW_POSITION[2]), `camera stayed at the overview, is at ${d.position.map((v) => v.toFixed(1)).join(", ")}`).toBeLessThan(0.8);
    // Every pod of the default floor identifiable: part of its rug in the frame, its banner readable.
    const rugs = await rugsOf(page);
    expect(rugs).toHaveLength(n);
    const mine = rugs.filter((r) => r.floor === defaultFloor);
    expect(mine.length).toBeGreaterThan(0);
    expect(await rugsOffScreen(page, mine)).toEqual([]);
    await expect(page.locator("[data-testid^=pod-banner-]")).toHaveCount(n);
    // The hero group's and the backdrop's banners readable; the floor's other pods are identifiable by their rugs (final-look).
    for (const id of [...heroIds, ...backdropPods]) await expect(page.getByTestId(`pod-banner-${id}`), `banner of ${id}`).toBeVisible();
    await capture(page, "attract-default-20s");
  });

  // rings slice (owner 2026-11-08: the thin rings under people's feet flashed and broke up): this replaced "digital
  // workers wear a halo that follows them when in focus". Nothing rings anyone on the floor any more (no kind halo, no
  // state, selected or team ring, no lead's double ring, no automation progress ring, no landing pulse): the person in
  // focus stands in a soft pool of light, status and role are on the uniform. The hidden-figure check is unchanged,
  // and now covers the progress bars over the heads too.
  test("nothing rings anyone on the floor; a soft pool under the person in focus only; nothing is drawn for a hidden figure", async ({ page }) => {
    await enter(page);
    const marks0 = await floorMarks(page);
    console.log(`floor marks at rest: rings ${JSON.stringify(marks0.rings)}, pools ${JSON.stringify(marks0.pools)}`);
    expect(marks0.rings, "no ring drawn anywhere").toEqual([]);
    expect(marks0.pools, "no pool under anyone at rest").toEqual([]);
    await capture(page, "markers-default-view");
    // Close on one AI worker and one person: the stranger's test is these two frames.
    const pair = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      return { ai: s.workers.find((w) => w.kind === "ai")!.id, human: s.humans[0].id };
    });
    for (const id of [pair.ai, pair.human]) {
      await page.evaluate((who) => window.__livingEnterpriseStore!.getState().focusWorker(who), id);
      await page.waitForTimeout(2500);
      await settled(page);
      const m = await floorMarks(page);
      expect(m.pools, "the focused person's pool, and only theirs").toEqual([id]);
      expect(m.rings).toEqual([]);
      await capture(page, id === pair.ai ? "markers-ai-closeup" : "markers-human-closeup");
    }
    await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.selectWorker(null); s.setPanelOpen(false); s.setCameraPreset("executive-overview"); });
    // Walk the hero mission: whoever a column hides from the camera has no bar or tag drawn.
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); }, hero.id);
    let checked = 0;
    for (let t = 0; t <= hero.durationMs; t += Math.round(hero.durationMs / 12)) {
      await seekTo(page, t);
      await framesLater(page, 2);
      const d = await scene(page);
      const bars = new Set((await barsNow(page)).filter((b) => b.wanted).map((b) => b.id));
      expect((await floorMarks(page)).rings, `no ring at ${t}`).toEqual([]);
      for (const id of d.hidden) {
        await expect(page.getByTestId(`nameplate-${id}`)).toBeHidden();
        expect(bars.has(id), `${id} is hidden behind something and has a bar at ${t}`).toBe(false);
        checked++;
      }
    }
    console.log(`hidden-figure checks: ${checked} tag(s) and bar(s) confirmed hidden across the mission`);
  });

  test("a speech bubble sits on its speaker's head, tail pointing at them, never covering them", async ({ page }) => {
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    const origin = (await page.getByTestId("office-canvas").boundingBox())!;
    let bubbles = 0;
    let captured = false;
    for (let t = 0; t <= hero.durationMs && bubbles < 6; t += 4000) {
      await seekTo(page, t);
      await page.waitForTimeout(120);
      const ids = await page.evaluate(() => [...document.querySelectorAll('[data-testid^="speech-"]:not([data-testid^="speech-tail-"])')]
        .filter((el) => (el.closest(".nameplate-hit") as HTMLElement | null)?.style.visibility === "visible")
        .map((el) => el.getAttribute("data-testid")!.slice("speech-".length)));
      if (ids.length === 0) continue;
      // Let the camera settle on the beat before measuring (and before the capture).
      await page.waitForTimeout(1800);
      // One read for everything, so the head position and the card rects come from the same frame.
      const measured = await page.evaluate(async (who) => {
        // Every person on screen this frame, from the projector itself (Gate 6B: a bubble never covers a person).
        const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
        const proj = await load("/src/scene/NameplateProjector.tsx") as { onScreen: { heads: { id: string; l: number; t: number; r: number; b: number }[] } };
        const faces = proj.onScreen.heads.map((h) => ({ ...h }));
        return who.map((id) => {
          const card = document.querySelector<HTMLElement>(`[data-testid="nameplate-${id}"]`);
          const tail = document.querySelector<HTMLElement>(`[data-testid="speech-tail-${id}"]`);
          const head = window.__le_scene!.heads[id];
          if (!card || !tail || !head || card.style.visibility !== "visible") return null;
          const c = card.getBoundingClientRect();
          const t = tail.getBoundingClientRect();
          return { id, card: { x: c.left, y: c.top, width: c.width, height: c.height }, tailX: t.left + t.width / 2, head, up: card.dataset.tail === "up", faces };
        });
      }, ids);
      for (const m of measured) {
        if (!m) continue;
        const { id, card } = m;
        const headX = m.head[0] + origin.x;
        const headY = m.head[1] + origin.y;
        expect(Math.abs(m.tailX - headX), `${id}: tail x ${m.tailX.toFixed(0)} vs head x ${headX.toFixed(0)}`).toBeLessThanOrEqual(24);
        if (m.up) expect(card.y, `${id}: bubble below the head has its tail on top`).toBeGreaterThanOrEqual(headY - 12);
        else expect(card.y + card.height, `${id}: bubble bottom ${(card.y + card.height).toFixed(0)} is above the head at ${headY.toFixed(0)}`).toBeLessThanOrEqual(headY + 12);
        // The speaker's head is not under the bubble.
        const covers = headX >= card.x && headX <= card.x + card.width && headY >= card.y && headY <= card.y + card.height;
        expect(covers, `${id}: the bubble covers the speaker's head`).toBe(false);
        // Nor anyone else's face (rects are stage px; the card is page px). 2 px slack for the scale and rounding.
        const under = m.faces.filter((f) => f.l + origin.x < card.x + card.width - 2 && f.r + origin.x > card.x + 2 && f.t + origin.y < card.y + card.height - 2 && f.b + origin.y > card.y + 2).map((f) => f.id);
        expect(under, `${id}: the bubble covers a person's face`).toEqual([]);
        bubbles++;
        if (!captured) { await capture(page, "speech-on-speaker"); captured = true; }
      }
    }
    console.log(`speech bubbles measured: ${bubbles}`);
    expect(bubbles).toBeGreaterThan(0);
  });
});
