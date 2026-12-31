import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import type { BotTask } from "@/lib/companyTypes";
import {
  TaskProgressBar,
  computePanelSubtaskProgress,
  computePhaseProgress,
  computeTaskSubtaskProgress,
  extractMarkdownChecklist,
} from "./TaskProgressBar";

function makeTask(id: string, overrides: Partial<BotTask> = {}): BotTask {
  return {
    taskId: id,
    title: `Task ${id}`,
    spec: "",
    status: "queued",
    deps: [],
    result: null,
    runId: "run-1",
    ...overrides,
  };
}

describe("TaskProgressBar helpers", () => {
  it("extracts markdown checklist subtasks accurately", () => {
    const spec = "Plan:\n- [x] Setup schema\n- [X] Build API\n- [ ] Write tests\n* [ ] Deploy";
    expect(extractMarkdownChecklist(spec)).toEqual({ completed: 2, total: 4 });
  });

  it("computes BotTask progress from spec checklist, child subtasks, or dependencies", () => {
    const withChecklist = makeTask("t1", { spec: "- [x] A\n- [ ] B\n- [x] C" });
    expect(computeTaskSubtaskProgress(withChecklist)).toEqual({
      completed: 2,
      total: 3,
      percent: 67,
      hasFailure: false,
    });

    const parent = makeTask("p1");
    const c1 = makeTask("c1", { deps: ["p1"], status: "done" });
    const c2 = makeTask("c2", { deps: ["p1"], status: "failed" });
    const c3 = makeTask("c3", { deps: ["p1"], status: "completed" });
    expect(computeTaskSubtaskProgress(parent, [parent, c1, c2, c3])).toEqual({
      completed: 2,
      total: 3,
      percent: 67,
      hasFailure: true,
    });

    const depTask = makeTask("d1", { deps: ["c1", "c3"] });
    expect(computeTaskSubtaskProgress(depTask, [c1, c3, depTask])).toEqual({
      completed: 2,
      total: 2,
      percent: 100,
      hasFailure: false,
    });

    expect(computeTaskSubtaskProgress(makeTask("plain"))).toBeNull();
  });

  it("computes phase progress and Task Chat panel progress", () => {
    expect(
      computePhaseProgress([
        { status: "done", approved: true },
        { status: "completed" },
        { status: "running" },
        { status: "queued" },
      ]),
    ).toEqual({ completed: 2, total: 4, percent: 50, hasFailure: false });

    expect(
      computePanelSubtaskProgress({
        threadMsgs: [
          { kind: "question", body: "Choose option?", resolutionStatus: "resolved" },
          { kind: "question", body: "Deploy now?", resolutionStatus: "open" },
          { kind: "chat", body: "- [x] Verify API\n- [ ] Run smoke test" },
        ],
      }),
    ).toEqual({ completed: 2, total: 4, percent: 50, hasFailure: false });
  });
});

describe("TaskProgressBar", () => {
  it("renders accessible progressbar with exact completion percentage and counts", () => {
    render(<TaskProgressBar completed={3} total={4} testId="hdr-prog" />);
    const bar = screen.getByRole("progressbar");
    expect(bar.getAttribute("aria-valuenow")).toBe("75");
    expect(screen.getByTestId("hdr-prog").textContent).toContain("3/4 · 75%");
  });

  it("renders compact mode cleanly and returns null when total is zero", () => {
    const { container, rerender } = render(<TaskProgressBar completed={1} total={2} compact testId="cmp-prog" />);
    expect(screen.getByTestId("cmp-prog").textContent).toBe("50%");
    rerender(<TaskProgressBar completed={0} total={0} testId="cmp-prog" />);
    expect(container.firstChild).toBeNull();
  });
});
