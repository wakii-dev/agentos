/** The bottleneck and the failure read at a glance on the strip and the scrubber, computed from the script. */
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_MISSIONS } from "@/demo/missions";
import type { Mission } from "@/domain/types";
import { useStore } from "@/engine/store";
import { fmt, setLocale } from "@/i18n";
import { findBottleneck } from "@/ui/collab/insights";
import { TimelineBar } from "@/ui/TimelineBar";
import { timelineMarks } from "./marks";
import { chipMaxWidth } from "./StepStrip";

const store = () => useStore.getState();
const m = { vi: "x", en: "x" };

/** Step `b` takes far longer than `a`; `c` fails for good; `a` failed once and recovered. */
const script: Mission = {
  ...DEMO_MISSIONS[0],
  id: "m_marks",
  durationMs: 1000,
  steps: [
    { id: "a", name: m, workerId: DEMO_MISSIONS[0].steps[0].workerId, inputs: [] },
    { id: "b", name: m, workerId: DEMO_MISSIONS[0].steps[0].workerId, inputs: ["a"] },
    { id: "c", name: m, workerId: DEMO_MISSIONS[0].steps[0].workerId, inputs: ["b"] },
  ],
  events: [
    { t: 0, type: "mission.started" },
    { t: 10, type: "step.started", stepId: "a" },
    { t: 20, type: "step.failed", stepId: "a", error: m },
    { t: 30, type: "step.retried", stepId: "a" },
    { t: 40, type: "step.completed", stepId: "a" },
    { t: 50, type: "step.started", stepId: "b" },
    { t: 600, type: "step.completed", stepId: "b" },
    { t: 610, type: "step.started", stepId: "c" },
    { t: 700, type: "step.failed", stepId: "c", error: m },
    { t: 710, type: "mission.completed", outcome: m },
  ],
};

const chip = (id: string) => screen.getByTestId("step-strip").querySelector(`[data-step-id="${id}"]`) as HTMLElement;
const marks = (kind: string) => screen.getByTestId("timeline-bar").querySelectorAll(`[data-mark="${kind}"]`);

beforeEach(() => {
  setLocale("vi");
  useStore.setState({ missions: [script, ...DEMO_MISSIONS], missionId: script.id });
  store().setMode("demo");
  store().reset();
});
afterEach(() => {
  cleanup();
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  store().reset();
});

describe("timelineMarks", () => {
  it("takes the bottleneck from the one analysis the Time Travel panel uses", () => {
    for (const mission of DEMO_MISSIONS) {
      const expected = findBottleneck(mission);
      expect(timelineMarks(mission).bottleneck?.stepId ?? null).toBe(expected?.stepId ?? null);
      expect(timelineMarks(mission).bottleneck?.durationMs ?? null).toBe(expected?.durationMs ?? null);
    }
  });
  it("finds the longest delay and every failure in the script", () => {
    const { bottleneck, ticks } = timelineMarks(script);
    expect(bottleneck).toEqual({ stepId: "b", startT: 50, durationMs: 550 });
    expect(ticks.filter((x) => x.kind === "failed").map((x) => x.t)).toEqual([20, 700]);
  });
  it("has no bottleneck in a script where nothing has run", () => {
    expect(timelineMarks({ ...script, events: [] }).bottleneck).toBeNull();
  });
});

describe("the scrubber", () => {
  it("marks the bottleneck as a band across its span, and each failure", () => {
    render(<TimelineBar />);
    const band = marks("bottleneck");
    expect(band).toHaveLength(1);
    expect(parseFloat((band[0] as HTMLElement).style.left)).toBeCloseTo(5);
    expect(parseFloat((band[0] as HTMLElement).style.width)).toBeCloseTo(55);
    expect(marks("failed")).toHaveLength(2);
  });
  it("makes a failure taller than the other ticks", () => {
    render(<TimelineBar />);
    expect(marks("failed")[0].className).toContain("h-2.5");
    expect(marks("completed")[0].className).not.toContain("h-2.5");
  });
});

describe("the step strip", () => {
  it("marks the bottleneck step, and says how long, once it has run", () => {
    render(<MemoryRouter><TimelineBar /></MemoryRouter>);
    act(() => store().seek(600));
    expect(chip("b").getAttribute("data-bottleneck")).toBe("true");
    expect(chip("b").getAttribute("aria-label")).toContain(`Nút thắt: ${fmt.duration(550)}`);
    expect(chip("a").getAttribute("data-bottleneck")).toBeNull();
  });
  it("does not announce a bottleneck that has not happened yet", () => {
    render(<MemoryRouter><TimelineBar /></MemoryRouter>);
    act(() => store().seek(45));
    expect(chip("b").getAttribute("data-step-status")).toBe("pending");
    expect(chip("b").getAttribute("data-bottleneck")).toBeNull();
  });
  it("marks a step that failed for good, in words as well as colour", () => {
    render(<MemoryRouter><TimelineBar /></MemoryRouter>);
    act(() => store().seek(705));
    expect(chip("c").getAttribute("data-step-status")).toBe("failed");
    expect(chip("c").getAttribute("aria-label")).toContain("Lỗi tại đây");
    expect(chip("c").querySelector("svg")).toBeTruthy();
  });
  it("keeps a recovered failure visible after the step succeeds, so a rewind can see it", () => {
    render(<MemoryRouter><TimelineBar /></MemoryRouter>);
    act(() => store().seek(45));
    expect(chip("a").getAttribute("data-step-status")).toBe("succeeded");
    expect(chip("a").getAttribute("data-recovered")).toBe("true");
    expect(chip("a").getAttribute("aria-label")).toContain("thử lại 1 lần");
    expect(chip("b").getAttribute("data-recovered")).toBeNull();
  });
});

describe("chipMaxWidth", () => {
  it("is what the strip applies to a resting chip", () => {
    render(<MemoryRouter><TimelineBar /></MemoryRouter>);
    expect(chip("a").style.maxWidth).toBe(`${chipMaxWidth(script.steps.length)}px`);
  });
});
