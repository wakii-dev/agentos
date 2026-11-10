/**
 * Human colleagues share the office with digital workers: same roster, same selection, their own card,
 * and never a number in a digital KPI. Humans are built here so the rule holds whatever the demo ships.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import type { HumanColleague, Mission } from "@/domain/types";
import { useStore } from "@/engine/store";
import { setLocale } from "@/i18n";
import { ColleaguesPanel } from "@/ui/ColleaguesPanel";
import { KpiBar } from "@/ui/KpiBar";
import { WorkerProfilePanel } from "@/ui/WorkerProfilePanel";

const store = () => useStore.getState();
const text = (el: Element | null) => el?.textContent ?? "";

const worker = DEMO_WORKERS[0];
const HUMAN: HumanColleague = {
  id: "h_lead", role: { vi: "Trưởng nhóm Thử nghiệm", en: "Test Team Lead" }, department: worker.department,
  responsibility: { vi: "Duyệt phạm vi xử lý sự cố", en: "Approves incident scope" }, look: worker.look, workstation: worker.workstation, baseState: "IDLE",
};

function Harness() {
  return <MemoryRouter><KpiBar /><ColleaguesPanel /><WorkerProfilePanel /></MemoryRouter>;
}

beforeEach(() => {
  setLocale("vi");
  useStore.setState({ humans: [HUMAN], missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id, workers: DEMO_WORKERS });
  store().setMode("demo");
  useStore.setState({ humans: [HUMAN] });
  store().reset();
  store().selectWorker(null);
});
afterEach(() => {
  cleanup();
  store().selectWorker(null);
  store().setMode("demo");
  useStore.setState({ humans: DEMO_HUMANS, missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  store().reset();
});

describe("roster", () => {
  it("lists a person in their department, beside the digital workers, clearly tagged", () => {
    render(<Harness />);
    const dept = screen.getByTestId(`dept-${HUMAN.department}`);
    const row = within(dept).getByTestId(`human-${HUMAN.id}`);
    expect(text(row)).toContain(HUMAN.role.vi);
    expect(text(within(row).getByTestId("human-tag"))).toBe("Nhân viên");
    expect(within(row).getByTestId("human-tag").className).toContain("text-human");
    expect(within(dept).getByTestId(`colleague-${worker.id}`)).toBeTruthy();
  });

  it("filters to people, and the digital filters leave people out", () => {
    render(<Harness />);
    const panel = screen.getByTestId("colleagues-panel");
    fireEvent.click(within(panel).getByRole("button", { name: "Nhân viên" }));
    expect(within(panel).getByTestId(`human-${HUMAN.id}`)).toBeTruthy();
    expect(within(panel).queryAllByTestId(/^colleague-w/)).toHaveLength(0);
    fireEvent.click(within(panel).getByRole("button", { name: "AI" }));
    expect(within(panel).queryByTestId(`human-${HUMAN.id}`)).toBeNull();
    fireEvent.click(within(panel).getByRole("button", { name: "Tự động hoá" }));
    expect(within(panel).queryByTestId(`human-${HUMAN.id}`)).toBeNull();
  });

  it("finds a person by role or responsibility", () => {
    render(<Harness />);
    const panel = screen.getByTestId("colleagues-panel");
    fireEvent.change(within(panel).getByRole("searchbox"), { target: { value: "phạm vi xử lý" } });
    expect(within(panel).getByTestId(`human-${HUMAN.id}`)).toBeTruthy();
  });

  it("counts digital workers and people apart", () => {
    render(<Harness />);
    const count = text(screen.getByTestId("roster-count"));
    expect(count).toContain(`${DEMO_WORKERS.length} nhân viên số`);
    expect(count).toContain("1 nhân viên");
  });

  it("selects a person the same way as a digital worker", () => {
    render(<Harness />);
    fireEvent.click(within(screen.getByTestId(`human-${HUMAN.id}`)).getByRole("button", { name: `Mở hồ sơ ${HUMAN.role.vi}` }));
    expect(store().selectedWorkerId).toBe(HUMAN.id);
    expect(screen.getByRole("dialog")).toBeTruthy();
  });
});

describe("a person's profile", () => {
  /** A script in which the person hands work to the first worker. */
  function missionWithHandoff(): Mission {
    const m = DEMO_MISSIONS[0];
    const label = { vi: "Giao phạm vi", en: "Hands over scope" };
    return { ...m, id: "m_with_human", events: [{ t: 0, type: "mission.started" }, { t: 1000, type: "handoff", stepId: m.steps[0].id, from: HUMAN.id, to: worker.id, label }, { t: m.durationMs - 1, type: "mission.completed", outcome: label }] };
  }

  it("is a simple card: role, department, responsibility, and it says the role is illustrative", () => {
    render(<Harness />);
    act(() => store().selectWorker(HUMAN.id));
    const dialog = screen.getByRole("dialog");
    expect(text(within(dialog).getByRole("heading", { level: 2 }))).toBe(HUMAN.role.vi);
    expect(text(within(dialog).getByTestId("human-responsibility"))).toBe(HUMAN.responsibility.vi);
    expect(text(within(dialog).getByTestId("human-illustrative"))).toContain("minh hoạ");
  });

  it("never implies a metric: no tabs, money, tokens or autonomy", () => {
    render(<Harness />);
    act(() => store().selectWorker(HUMAN.id));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryAllByRole("tab")).toHaveLength(0);
    expect(within(dialog).queryByRole("meter")).toBeNull();
    expect(text(dialog)).not.toMatch(/\$|token|Lương|\bL[0-5]\b|\b0%/i);
    expect(within(dialog).queryByTestId("profile-glance")).toBeNull();
  });

  it("lists the digital workers they work with, from handoffs", () => {
    const m = missionWithHandoff();
    useStore.setState({ missions: [m, ...DEMO_MISSIONS], missionId: m.id });
    render(<Harness />);
    act(() => { store().seek(5000); store().selectWorker(HUMAN.id); });
    expect(text(screen.getByTestId("human-partners"))).toContain(worker.name);
  });

  it("says so when they are working with nobody yet, rather than showing an empty list", () => {
    render(<Harness />);
    act(() => store().selectWorker(HUMAN.id));
    expect(text(screen.getByTestId("human-partners"))).toContain("Chưa phối hợp");
  });

  it("shows a worker's partner by role, never as a raw id", () => {
    const m = missionWithHandoff();
    useStore.setState({ missions: [m, ...DEMO_MISSIONS], missionId: m.id });
    render(<Harness />);
    act(() => { store().seek(1500); store().selectWorker(worker.id); });
    expect(text(screen.getByTestId("glance-with"))).toContain(HUMAN.role.vi);
    expect(text(screen.getByTestId("glance-with"))).not.toContain(HUMAN.id);
  });
});

describe("what a person did in this mission", () => {
  it("shows what they decided, by what it was, with no figures", () => {
    const m = DEMO_MISSIONS[0];
    const title = { vi: "Duyệt xuất dữ liệu", en: "Approve the export" };
    const step = m.steps[0];
    const script: Mission = {
      ...m, id: "m_decided",
      events: [
        { t: 0, type: "mission.started" },
        { t: 100, type: "step.started", stepId: step.id },
        { t: 200, type: "approval.requested", stepId: step.id, title, risk: "low", approverId: HUMAN.id },
        { t: 300, type: "approval.decided", stepId: step.id, decision: "approved", by: HUMAN.id },
        { t: m.durationMs - 1, type: "mission.completed", outcome: title },
      ],
    };
    useStore.setState({ missions: [script, ...DEMO_MISSIONS], missionId: script.id });
    render(<Harness />);
    act(() => { store().seek(250); store().selectWorker(HUMAN.id); });
    expect(text(screen.getByTestId("human-actions"))).toContain(`Đang chờ quyết định: ${title.vi}`);
    act(() => store().seek(400));
    const after = text(screen.getByTestId("human-actions"));
    expect(after).toContain(`Đã duyệt: ${title.vi}`);
    expect(after).not.toContain("$");
  });

  it("shows what they handed over, and to whom", () => {
    const m = DEMO_MISSIONS[0];
    const label = { vi: "Giao phạm vi", en: "Hands over scope" };
    const script: Mission = {
      ...m, id: "m_handed",
      events: [
        { t: 0, type: "mission.started" },
        { t: 100, type: "handoff", stepId: m.steps[0].id, from: HUMAN.id, to: worker.id, label },
        { t: m.durationMs - 1, type: "mission.completed", outcome: label },
      ],
    };
    useStore.setState({ missions: [script, ...DEMO_MISSIONS], missionId: script.id });
    render(<Harness />);
    act(() => { store().seek(200); store().selectWorker(HUMAN.id); });
    expect(text(screen.getByTestId("human-actions"))).toContain(`Đã giao cho ${worker.name}: ${label.vi}`);
  });

  it("says so when they have done nothing in this mission yet", () => {
    render(<Harness />);
    act(() => store().selectWorker(HUMAN.id));
    expect(text(screen.getByTestId("human-actions"))).toContain("Chưa có quyết định");
  });
});

describe("KPIs stay digital", () => {
  const values = () => ["value", "hours", "cost", "success", "active"].map((id) => text(screen.getByTestId(`kpi-${id}-value`)));

  it("does not move a single number when people join", () => {
    useStore.setState({ humans: [] });
    const { unmount } = render(<Harness />);
    const without = values();
    unmount();
    useStore.setState({ humans: [HUMAN, { ...HUMAN, id: "h_other" }] });
    render(<Harness />);
    expect(values()).toEqual(without);
  });

  it("labels the headcount tile as digital and mentions people once, quietly", () => {
    render(<Harness />);
    expect(text(screen.getByTestId("kpi-active-label"))).toBe("Nhân viên số");
    expect(screen.getByTestId("kpi-active").getAttribute("title")).toContain("cùng 1 nhân viên");
  });

  it("does not mention people when there are none", () => {
    useStore.setState({ humans: [] });
    render(<Harness />);
    expect(screen.getByTestId("kpi-active").getAttribute("title")).not.toContain("cùng");
  });
});

describe("Live Mode", () => {
  it("has no people, no people filter, and survives a person having been selected", async () => {
    render(<Harness />);
    act(() => store().selectWorker(HUMAN.id));
    act(() => store().setMode("live"));
    expect(store().humans).toEqual([]);
    // The drawer slides out rather than vanishing.
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const panel = screen.getByTestId("colleagues-panel");
    expect(within(panel).queryByRole("button", { name: "Nhân viên" })).toBeNull();
    expect(text(within(panel).getByTestId("roster-count"))).toMatch(/nhân viên số$/);
  });
});

describe("one person leads many digital workers", () => {
  const OTHER: HumanColleague = { ...HUMAN, id: "h_other", role: { vi: "Giám đốc Thử nghiệm", en: "Test Director" }, department: DEMO_WORKERS[1].department };
  const [a, b, c] = DEMO_WORKERS;
  /** `a` and `b` under HUMAN, `c` unassigned, everyone else cleared. */
  function cast(lead: (w: (typeof DEMO_WORKERS)[number]) => string | undefined) {
    useStore.setState({ humans: [HUMAN, OTHER], workers: DEMO_WORKERS.map((w) => ({ ...w, supervisorId: lead(w) })) });
  }
  const castTeam = () => cast((w) => (w.id === a.id || w.id === b.id ? HUMAN.id : undefined));
  afterEach(() => useStore.setState({ workers: DEMO_WORKERS }));

  describe("a person's card", () => {
    it("puts their team first, with live state", () => {
      castTeam();
      render(<Harness />);
      act(() => store().selectWorker(HUMAN.id));
      const team = screen.getByTestId("human-team");
      expect(text(team)).toContain("Đội nhân viên số của tôi");
      expect(within(team).getAllByRole("button").map((x) => x.getAttribute("data-testid"))).toEqual([`team-worker-${a.id}`, `team-worker-${b.id}`]);
      const first = screen.getByTestId("human-responsibility");
      expect(team.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(text(within(team).getByTestId(`team-worker-${a.id}`))).toContain(a.name);
      expect(text(within(team).getByTestId(`team-worker-${a.id}`))).toContain("Sẵn sàng");
    });

    it("follows a worker's state as the mission moves", () => {
      const m = DEMO_MISSIONS[0];
      const step = m.steps[0];
      const started = m.events.find((e) => e.type === "step.started" && e.stepId === step.id)!;
      cast((w) => (w.id === step.workerId ? HUMAN.id : undefined));
      render(<Harness />);
      act(() => store().selectWorker(HUMAN.id));
      const row = screen.getByTestId(`team-worker-${step.workerId}`);
      expect(text(row)).toContain("Sẵn sàng");
      act(() => store().seek(started.t + 1));
      expect(text(row)).not.toContain("Sẵn sàng");
    });

    it("opens a worker's profile from the team", () => {
      castTeam();
      render(<Harness />);
      act(() => store().selectWorker(HUMAN.id));
      fireEvent.click(screen.getByTestId(`team-worker-${b.id}`));
      expect(store().selectedWorkerId).toBe(b.id);
      expect(text(within(screen.getByRole("dialog")).getByRole("heading", { level: 2 }))).toBe(b.baseName ?? b.name);
    });

    it("has no empty team heading for someone who leads nobody", () => {
      castTeam();
      render(<Harness />);
      act(() => store().selectWorker(OTHER.id));
      expect(screen.queryByTestId("human-team")).toBeNull();
      expect(text(screen.getByRole("dialog"))).not.toContain("Đội nhân viên số của tôi");
    });

    it("still implies no metric about the person, and says the relation is illustrative", () => {
      castTeam();
      render(<Harness />);
      act(() => store().selectWorker(HUMAN.id));
      const dialog = screen.getByRole("dialog");
      expect(text(dialog)).not.toMatch(/\$|token|Lương|\b0%/i);
      expect(text(within(dialog).getByTestId("human-illustrative"))).toContain("đội nhân viên số là minh hoạ");
    });
  });

  describe("a worker's profile", () => {
    it("names their person in the glance strip, and opens the person's card", () => {
      castTeam();
      render(<Harness />);
      act(() => store().selectWorker(a.id));
      const line = screen.getByTestId("glance-supervisor");
      expect(text(line)).toContain(HUMAN.role.vi);
      expect(text(line)).toContain("minh hoạ");
      fireEvent.click(within(line).getByTestId("open-supervisor"));
      expect(store().selectedWorkerId).toBe(HUMAN.id);
      expect(screen.getByTestId("human-team")).toBeTruthy();
    });

    it("renders no line at all without a supervisor", () => {
      castTeam();
      render(<Harness />);
      act(() => store().selectWorker(c.id));
      expect(screen.queryByTestId("glance-supervisor")).toBeNull();
      expect(text(screen.getByTestId("profile-glance"))).not.toContain("Người phụ trách");
    });

    it("renders no line for a supervisor who is not here, never a raw id", () => {
      cast(() => "h_gone");
      render(<Harness />);
      act(() => store().selectWorker(a.id));
      expect(screen.queryByTestId("glance-supervisor")).toBeNull();
      expect(text(screen.getByRole("dialog"))).not.toContain("h_gone");
    });

    it("renders no line in Live Mode", () => {
      castTeam();
      render(<Harness />);
      act(() => { store().setMode("live"); store().selectWorker(a.id); });
      expect(screen.queryByTestId("glance-supervisor")).toBeNull();
      expect(text(screen.getByTestId("profile-glance"))).not.toContain("Người phụ trách");
    });
  });

  describe("the roster", () => {
    const rowsIn = (el: HTMLElement) => within(el).queryAllByTestId(/^colleague-w/).map((x) => x.getAttribute("data-testid"));

    it("puts a person over their team, and says how many", () => {
      cast((w) => (w.department === HUMAN.department ? HUMAN.id : undefined));
      render(<Harness />);
      const group = screen.getByTestId(`team-${HUMAN.id}`);
      const inDept = store().workers.filter((w) => w.department === HUMAN.department);
      expect(rowsIn(screen.getByTestId(`team-members-${HUMAN.id}`))).toEqual(inDept.map((w) => `colleague-${w.id}`));
      expect(within(group).getByTestId(`human-${HUMAN.id}`)).toBeTruthy();
      expect(text(within(group).getByTestId("human-team-size"))).toBe(`Phụ trách ${inDept.length} nhân viên số`);
    });

    it("shows a lead from elsewhere in the department where their team sits", () => {
      const elsewhere = DEMO_WORKERS.find((w) => w.department !== HUMAN.department)!;
      cast((w) => (w.id === elsewhere.id ? HUMAN.id : undefined));
      render(<Harness />);
      const dept = screen.getByTestId(`dept-${elsewhere.department}`);
      expect(rowsIn(within(dept).getByTestId(`team-members-${HUMAN.id}`))).toEqual([`colleague-${elsewhere.id}`]);
    });

    it("labels the relation once, not on every row", () => {
      castTeam();
      render(<Harness />);
      expect(screen.getAllByTestId("relation-illustrative")).toHaveLength(1);
      expect(text(screen.getByTestId("colleagues-panel")).match(/minh hoạ/g)).toHaveLength(1);
    });

    it("does not label a relation that does not exist", () => {
      cast(() => undefined);
      render(<Harness />);
      expect(screen.queryByTestId("relation-illustrative")).toBeNull();
    });

    it("keeps the filters working: a digital filter is flat, with nobody lost", () => {
      castTeam();
      render(<Harness />);
      const panel = screen.getByTestId("colleagues-panel");
      fireEvent.click(within(panel).getByRole("button", { name: "AI" }));
      expect(within(panel).queryByTestId(`team-members-${HUMAN.id}`)).toBeNull();
      expect(rowsIn(panel).sort()).toEqual(store().workers.filter((w) => w.kind === "ai").map((w) => `colleague-${w.id}`).sort());
    });

    it("keeps the filters working: the people filter shows people only", () => {
      castTeam();
      render(<Harness />);
      const panel = screen.getByTestId("colleagues-panel");
      fireEvent.click(within(panel).getByRole("button", { name: "Nhân viên" }));
      expect(rowsIn(panel)).toEqual([]);
      expect(within(panel).getByTestId(`human-${HUMAN.id}`)).toBeTruthy();
      expect(within(panel).getByTestId(`human-${OTHER.id}`)).toBeTruthy();
    });

    it("keeps search working: a worker found without their person is still listed", () => {
      castTeam();
      render(<Harness />);
      const panel = screen.getByTestId("colleagues-panel");
      fireEvent.change(within(panel).getByRole("searchbox"), { target: { value: a.name } });
      expect(rowsIn(panel)).toContain(`colleague-${a.id}`);
    });

    it("falls back to a flat list in Live Mode, with no relation label", () => {
      castTeam();
      render(<Harness />);
      act(() => store().setMode("live"));
      const panel = screen.getByTestId("colleagues-panel");
      expect(within(panel).queryByTestId(`team-${HUMAN.id}`)).toBeNull();
      expect(screen.queryByTestId("relation-illustrative")).toBeNull();
      expect(rowsIn(panel)).toHaveLength(store().workers.length);
    });
  });
});
