/**
 * The intro overlay (T-17, intro tour 2026-11-08). The reduced-motion rule: the viewer's preference skips
 * the intro's motion, except during a presentation, which always plays it; the overlay reads the rule
 * through `useIntroReducedMotion`, the same hook scene/CinematicIntro.tsx reads. The tour's captions come
 * from its plan (scene/intro/tour.ts) and sit in the bottom letterbox bar; they are few, short, in vi and
 * en, and free of the banned jargon. jsdom, plain DOM assertions.
 */
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import * as THREE from "three";
import { missionEconomy } from "@/domain/economics";
import { floorOf } from "@/engine/levels";
import { PRESET_FLOOR, PRESET_POSE } from "@/engine/presets";
import { STAGE_FOV_DEG } from "@/scene/cameraShots";
import { PRODUCT } from "@/ui/labels";
import { TOP_INSET } from "@/ui/shell/layout";
import { useStore } from "@/engine/store";
import { fmt, t } from "@/i18n";
import { introClock, resetIntroClock } from "@/scene/intro/clock";
import { stateAt } from "@/scene/intro/moments";
import type { TourPlan } from "@/scene/intro/tour";
import { introReducedMotion, IntroOverlay } from "./IntroOverlay";
import { captionAt, captionLine } from "./IntroOverlay.captions";
import { INTRO_MSG } from "./IntroOverlay.messages";
import { useIntroCard } from "./introCard";

const store = () => useStore.getState();
/** The card's height, one line and its padding, measured in the browser (px), and a standing person's head over the floor (m). */
const CARD_H_PX = 56;
const STANDING_HEAD_M = 1.75;

/** Just enough of a plan for the overlay: one caption over the first ten seconds. */
const PLAN = { duration: 45, missionId: null, captions: [{ id: "entry", from: 0, to: 10, people: [] }] } as unknown as TourPlan;

beforeEach(() => {
  store().setPresentation({ active: false, scene: 0 });
  store().setReducedMotion(false);
  resetIntroClock(false);
});
afterEach(() => {
  cleanup();
  store().setPresentation({ active: false, scene: 0 });
  store().setReducedMotion(false);
  store().setIntro("done");
  resetIntroClock(true);
});

describe("introReducedMotion", () => {
  it.each([
    [false, false, false],
    [true, false, true],
    [false, true, false],
    [true, true, false],
  ])("prefers reduced %s, presenting %s ⇒ reduced %s", (prefers, presenting, reduced) => {
    expect(introReducedMotion(prefers, presenting)).toBe(reduced);
  });
});

describe("IntroOverlay under reduced motion", () => {
  const playing = () => {
    render(<div data-testid="office-canvas"><IntroOverlay /></div>);
    act(() => { store().setIntro("playing"); });
    // The scene has planned the tour and is one second in.
    introClock.plan = PLAN;
    introClock.elapsed = 1;
    return screen.getByTestId("intro-overlay");
  };

  it("outside a presentation: no letterbox, no captions", () => {
    act(() => { store().setReducedMotion(true); });
    const overlay = playing();
    expect(overlay.getAttribute("data-reduced")).toBe("true");
    expect(screen.queryByTestId("intro-bar-top")).toBeNull();
    expect(screen.queryByTestId("intro-bar-bottom")).toBeNull();
    expect(screen.queryByTestId("intro-caption")).toBeNull();
    expect(screen.getByTestId("skip-intro")).toBeTruthy();
  });

  it("in a presentation: the whole intro plays, letterbox and captions, and the show's bar replaces Skip", async () => {
    act(() => { store().setReducedMotion(true); store().setPresentation({ active: true, scene: 0 }); });
    const overlay = playing();
    expect(overlay.getAttribute("data-reduced")).toBe("false");
    expect(screen.getByTestId("intro-bar-top")).toBeTruthy();
    const bottom = screen.getByTestId("intro-bar-bottom");
    const caption = await screen.findByTestId("intro-caption");
    // The caption sits in the bottom bar's strip, never over the picture.
    const strip = screen.getByTestId("intro-caption-bar");
    expect(strip.contains(caption)).toBe(true);
    expect(strip.style.height).toBe(bottom.style.height);
    expect(screen.queryByTestId("skip-intro")).toBeNull();
  });
});

describe("the closing title card", () => {
  it("keeps the shared flag up until its fade has finished, so the stage's pill never comes up under it", async () => {
    render(<div data-testid="office-canvas"><IntroOverlay /></div>);
    act(() => { store().setIntro("playing"); });
    act(() => { store().setIntro("done"); });
    expect(screen.getByTestId("intro-title-card")).toBeTruthy();
    expect(useIntroCard.getState().shown).toBe(true);
    // 3.5 s up, then a 0.8 s fade: half a second into the fade the card is still drawn and the flag still up.
    await act(() => new Promise((r) => setTimeout(r, 3_900)));
    expect(useIntroCard.getState().shown).toBe(true);
    await waitFor(() => expect(screen.queryByTestId("intro-title-card")).toBeNull(), { timeout: 3_000 });
    expect(useIntroCard.getState().shown).toBe(false);
  }, 10_000);
});

// Review (intro 09, 10): the card covered a seated person's legs, touched the walker's foot, and repeated the header's words.
describe("what the closing title card says and where it stands", () => {
  it("says the product's line, not the name the header already shows", () => {
    render(<div data-testid="office-canvas"><IntroOverlay /></div>);
    act(() => { store().setIntro("playing"); });
    act(() => { store().setIntro("done"); });
    const card = screen.getByTestId("intro-title-card");
    expect(card.textContent).toBe(t(PRODUCT.subtitle));
    expect(card.textContent).not.toContain(t(PRODUCT.title));
    expect(card.style.top).toBe(`${TOP_INSET}px`);
  });

  it("stands above every head of the floor the tour lands on, at 1440x900", () => {
    const pose = PRESET_POSE["executive-overview"];
    const floor = PRESET_FLOOR["executive-overview"]!;
    const cam = new THREE.PerspectiveCamera(STAGE_FOV_DEG, 1440 / 900, 0.25, 1000);
    cam.position.set(...pose.position);
    cam.lookAt(...pose.target);
    cam.updateMatrixWorld();
    const people = [...store().workers, ...store().humans].filter((p) => floorOf(p.workstation.position[1]) === floor);
    const tops = people.map((p) => { const [x, y, z] = p.workstation.position; return (0.5 - new THREE.Vector3(x, y + STANDING_HEAD_M, z).project(cam).y * 0.5) * 900; });
    expect(people.length).toBeGreaterThan(0);
    expect(Math.min(...tops)).toBeGreaterThan(TOP_INSET + CARD_H_PX);
  });
});

describe("the tour's captions", () => {
  it("follow the plan: one at a time, none outside its span", () => {
    expect(captionAt(PLAN, 0.5)?.id).toBe("entry");
    expect(captionAt(PLAN, 10)).toBeNull();
    expect(captionAt(null, 1)).toBeNull();
  });

  it("set the value created as the result's figure, large in the bar, with the words round it", () => {
    const s = store();
    const m = s.missions.find((x) => missionEconomy(x, stateAt(s, x, x.durationMs).snapshot).valueUsd > 0)!;
    const done = stateAt(s, m, m.durationMs);
    const plan = { duration: 45, missionId: m.id, captions: [] } as unknown as TourPlan;
    const line = captionLine({ id: "result", from: 0, to: 1, people: [] }, plan, done)!;
    const value = fmt.usd(missionEconomy(m, done.snapshot).valueUsd, 0);
    expect(line.figure).toBe(value);
    expect(line.before + line.figure + line.after).toBe(line.text);
    expect(line.text).toBe(t(INTRO_MSG.resultValue, { value }));
    // Before the store has finished the mission there is no result, and the other captions carry no figure.
    expect(captionLine({ id: "result", from: 0, to: 1, people: [] }, plan, stateAt(s, m, 0))).toBeNull();
    expect(captionLine({ id: "entry", from: 0, to: 1, people: [] }, plan, done)).toMatchObject({ figure: null, after: "" });
  });

  it("are short, in both languages, and use no jargon", () => {
    const banned = /\bagents?\b|archetype|op-chain|trợ lý/i; // naming-ignore: the banned copy words this test asserts are absent
    for (const [key, msg] of Object.entries(INTRO_MSG)) {
      for (const text of [msg.vi, msg.en]) {
        expect(text.length, key).toBeGreaterThan(0);
        // Room for an interpolated title, role or value; still one short line in the bar.
        expect(text.length, key).toBeLessThanOrEqual(48);
        expect(text, key).not.toMatch(banned);
      }
    }
  });
});
