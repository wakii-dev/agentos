/** The worker profile: what it surfaces at a glance on open, and Digital Trust. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { useStore } from "@/engine/store";
import { setLocale, t } from "@/i18n";
import { WorkerProfilePanel } from "@/ui/WorkerProfilePanel";
import { money } from "@/ui/shell/money";
import { autonomyOf } from "./autonomy";
import { KNOWN_SKILL_TYPES, plainTerms, skillTypeLabel } from "./glossary";

const store = () => useStore.getState();
const text = (el: Element | null) => el?.textContent ?? "";

function open(workerId: string, level?: number) {
  if (level !== undefined) store().setLive({ state: "disconnected" }, DEMO_WORKERS.map((w) => (w.id === workerId ? { ...w, delegationLevel: level } : w)));
  render(<WorkerProfilePanel />);
  act(() => store().selectWorker(workerId));
}

beforeEach(() => {
  setLocale("vi");
  store().setMode("demo");
  store().setLive({ state: "disconnected" }, DEMO_WORKERS);
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  store().reset();
});
afterEach(() => {
  cleanup();
  store().selectWorker(null);
  store().setMode("demo");
  store().setLive({ state: "disconnected" }, DEMO_WORKERS);
  store().reset();
});

describe("where a worker comes from (Stage 5)", () => {
  it("a real worker's run says where its data comes from and how many copies run, in plain words; the heading is the worker's own name", () => {
    const run = DEMO_WORKERS.find((w) => w.instanceOf === "w_coordinator" && w.instance === 2)!;
    open(run.id);
    const dialog = screen.getByRole("dialog");
    expect(text(within(dialog).getByRole("heading", { level: 2 }))).toBe("An Điều Phối Ticket AMS");
    expect(text(within(dialog).getByTestId("profile-provenance"))).toBe("Mô phỏng theo hồ sơ trên nền tảng, 07/11/2026");
    // Demo Mode: nothing beside a "Mô phỏng" tag may claim to be real (review r3-2).
    expect(text(dialog)).not.toMatch(/thật/i);
    expect(text(within(dialog).getByTestId("profile-runs"))).toBe(`Làm song song ở ${run.instances} bàn · Hồ sơ này ở bàn 2`);
    expect(text(dialog)).toContain(plainTerms(t(run.capabilities[0])));
  });

  it("a demo role makes no provenance claim, carries no illustration tag and has a single run", () => {
    const role = DEMO_WORKERS.find((w) => w.source === "roster")!;
    open(role.id);
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByTestId("profile-provenance")).toBeNull();
    expect(within(dialog).queryByTestId("profile-runs")).toBeNull();
    expect(text(within(dialog).getByRole("heading", { level: 2 }).closest("header"))).not.toMatch(/minh hoạ|minh họa/);
    expect(text(within(dialog).getByRole("heading", { level: 2 }))).toBe(role.name);
  });

  it("a worker with one run shows no run count", () => {
    open("w_sentinel");
    expect(screen.queryByTestId("profile-runs")).toBeNull();
    expect(screen.getByTestId("profile-provenance")).toBeTruthy();
  });
});

describe("at a glance", () => {
  it("surfaces identity, current work, partners and value above the tabs, whichever tab is open", () => {
    const w = DEMO_WORKERS[0];
    open(w.id);
    const dialog = screen.getByRole("dialog");
    expect(text(within(dialog).getByRole("heading", { level: 2 }))).toBe(w.baseName ?? w.name);
    const glance = within(dialog).getByTestId("profile-glance");
    expect(text(within(glance).getByTestId("glance-value"))).toContain(money(w.stats.businessValueUsd));
    fireEvent.click(within(dialog).getByRole("tab", { name: "Lịch sử" }));
    expect(within(dialog).getByTestId("profile-glance")).toBeTruthy();
  });

  it("says what a worker is about to do, rather than an empty statement", () => {
    const mission = DEMO_MISSIONS[0];
    const step = mission.steps[0];
    open(step.workerId);
    expect(text(screen.getByTestId("glance-now"))).toBe(`Sắp tới: ${t(step.name)}`);
    expect(text(screen.getByTestId("glance-with"))).not.toBe("");
  });

  it("says what a worker did last, once they are done, and with whom", () => {
    const mission = DEMO_MISSIONS[0];
    const step = mission.steps.find((s) => s.inputs.length > 0)!;
    const lastOfWorker = [...mission.steps].reverse().find((s) => s.workerId === step.workerId)!;
    open(step.workerId);
    act(() => store().seek(mission.durationMs));
    expect(text(screen.getByTestId("glance-now"))).toBe(`Vừa xong: ${t(lastOfWorker.name)}`);
    expect(screen.getByTestId("glance-with").getAttribute("title")).toBeTruthy();
  });

  it("says so plainly when a worker is not in this mission at all", () => {
    const inMission = new Set(DEMO_MISSIONS[0].steps.map((s) => s.workerId));
    const outside = DEMO_WORKERS.find((w) => !inMission.has(w.id))!;
    open(outside.id);
    expect(text(screen.getByTestId("glance-now"))).toBe("Không tham gia nhiệm vụ này");
  });

  it("resolves the worker it was opened for, mid-mission", () => {
    const mission = DEMO_MISSIONS[0];
    const step = mission.steps[1];
    const started = mission.events.find((e) => e.type === "step.started" && e.stepId === step.id)!;
    act(() => store().seek(started.t + 1));
    open(step.workerId);
    expect(screen.getByTestId("worker-profile").getAttribute("data-worker-id")).toBe(step.workerId);
    expect(text(screen.getByTestId("glance-now"))).toContain(t(step.name));
  });

  it("follows the mission: the running step and the colleagues around it", () => {
    const mission = DEMO_MISSIONS[0];
    const step = mission.steps.find((s) => s.inputs.length > 0)!;
    const feeder = mission.steps.find((s) => s.id === step.inputs[0])!;
    const started = mission.events.find((e) => e.type === "step.started" && e.stepId === step.id)!;
    open(step.workerId);
    act(() => store().seek(started.t + 1));
    expect(text(screen.getByTestId("glance-now"))).toContain(t(step.name));
    if (feeder.workerId !== step.workerId) {
      const feeding = DEMO_WORKERS.find((w) => w.id === feeder.workerId)!;
      const name = feeding.baseName ?? feeding.name;
      expect(screen.getByTestId("glance-with").getAttribute("title")).toContain(name);
    }
  });

  it("shows neither the demo script nor a $0 in Live Mode", () => {
    const w = DEMO_WORKERS[0];
    open(w.id);
    act(() => store().setMode("live"));
    const glance = screen.getByTestId("profile-glance");
    expect(text(glance)).not.toContain("$");
    expect(text(within(glance).getByTestId("glance-now"))).toBe("Chưa có dữ liệu");
    fireEvent.click(screen.getByRole("tab", { name: "Hoạt động" }));
    expect(text(screen.getByTestId("profile-tab-activity"))).toContain("Chưa có dữ liệu");
    fireEvent.click(screen.getByRole("tab", { name: "Lịch sử" }));
    expect(screen.queryByTestId("recent-executions")).toBeNull();
  });
});

describe("Economy tab for an automation worker", () => {
  it("explains there are no tokens, instead of a grid of zeros and N/A", () => {
    const w = DEMO_WORKERS.find((x) => x.kind === "automation")!;
    open(w.id);
    fireEvent.click(screen.getByRole("tab", { name: "Kinh tế" }));
    const section = screen.getByTestId("token-economics");
    expect(text(section)).toContain("không tốn token");
    expect(text(section)).not.toMatch(/N\/A|\$/);
  });
});

describe("Digital Trust", () => {
  const openEconomy = (id: string, level?: number) => {
    open(id, level);
    fireEvent.click(screen.getByRole("tab", { name: "Kinh tế" }));
  };

  it("shows the worker's real delegation level, in plain language", () => {
    const w = DEMO_WORKERS[0];
    openEconomy(w.id);
    const a = autonomyOf(w.delegationLevel);
    const trust = screen.getByTestId("digital-trust");
    expect(text(within(trust).getByTestId("autonomy-level"))).toBe(`Cấp ${w.delegationLevel}`);
    expect(text(within(trust).getByTestId("autonomy"))).toContain(t(a.label));
  });

  it("says a person must approve from L3 up, and not below", () => {
    const id = DEMO_WORKERS[0].id;
    openEconomy(id, 3);
    expect(text(screen.getByTestId("autonomy-approval"))).toBe("Cần người phê duyệt");
    cleanup();
    openEconomy(id, 2);
    expect(text(screen.getByTestId("autonomy-approval"))).toBe("Không có cổng phê duyệt");
  });

  it("puts autonomy beside success, failure and intervention", () => {
    openEconomy(DEMO_WORKERS[0].id);
    const trust = text(screen.getByTestId("digital-trust"));
    for (const label of ["Mức tự chủ", "Tỉ lệ thành công", "Tỉ lệ lỗi", "Tỉ lệ can thiệp"]) expect(trust).toContain(label);
  });

  it("keeps the five dimensions in the owner's order", () => {
    openEconomy(DEMO_WORKERS[0].id);
    const bars = within(screen.getByTestId("dimension-bars")).getAllByRole("meter");
    expect(bars.map((b) => b.getAttribute("aria-label"))).toEqual(["Lương số", "Năng suất", "Đóng góp", "Phối hợp", "Tin cậy"]);
  });

  it("states autonomy at a glance in words, not a bare code", () => {
    const w = DEMO_WORKERS[0];
    open(w.id);
    const a = autonomyOf(w.delegationLevel);
    expect(text(screen.getByTestId("profile-autonomy"))).toContain(`${t(a.level)} · ${t(a.label)}`);
    expect(text(screen.getByTestId("profile-autonomy"))).not.toMatch(/\bL\d\b/);
    expect(text(screen.getByRole("dialog").querySelector("header"))).not.toContain(w.skillTypes[0]);
  });
});

describe("plain words on the Overview tab", () => {
  it("shows skill types in words, keeping the id only as a tooltip", () => {
    const w = DEMO_WORKERS.find((x) => x.skillTypes.includes("transform") || x.skillTypes.includes("fetch"))!;
    open(w.id);
    const tab = text(screen.getByTestId("tab-overview"));
    for (const id of w.skillTypes) {
      expect(tab).toContain(t(skillTypeLabel(id)));
      expect(tab).not.toContain(id);
    }
  });

  it("has words for every skill type on the roster and in the platform registry", () => {
    for (const id of new Set(DEMO_WORKERS.flatMap((x) => x.skillTypes))) expect(KNOWN_SKILL_TYPES).toContain(id);
    expect(KNOWN_SKILL_TYPES).toHaveLength(17);
  });

  it("keeps an id it does not know visible rather than blank", () => {
    expect(skillTypeLabel("something_new")).toEqual({ vi: "something_new", en: "something_new" });
  });

  it("glosses English terms in real workflow names, in Vietnamese only", () => {
    expect(plainTerms("Theo dõi SLA & nhắc assignee (bước 7)")).toBe("Theo dõi SLA & nhắc người phụ trách (bước 7)");
    expect(plainTerms("Gắn trường monitor & chuyển team dự án (bước 5)")).toBe("Gắn trường theo dõi & chuyển nhóm dự án (bước 5)");
    expect(plainTerms("Phản hồi kết quả cho requester (bước 8)")).toBe("Phản hồi kết quả cho người yêu cầu (bước 8)");
    expect(plainTerms("Điều phối ticket AMS")).toBe("Điều phối yêu cầu hỗ trợ");
    setLocale("en");
    expect(plainTerms("Remind the assignee")).toBe("Remind the assignee");
    setLocale("vi");
  });

  it("leaves no raw term on any worker's Overview tab", () => {
    for (const w of DEMO_WORKERS) {
      open(w.id);
      expect(text(screen.getByTestId("tab-overview"))).not.toMatch(/assignee/i);
      cleanup();
      act(() => store().selectWorker(null));
    }
  });
});

// Review r3-2: executives read this panel. No developer's word in its header, no worker's profile says where it was built.
describe("the profile speaks to an executive", () => {
  it.each(["vi", "en"] as const)("no platform name, environment or run jargon in the header (%s)", (locale) => {
    setLocale(locale);
    const run = DEMO_WORKERS.find((w) => w.instanceOf === "w_coordinator" && w.instance === 2)!;
    open(run.id);
    const header = text(screen.getByRole("dialog").querySelector("header"));
    expect(header).not.toMatch(/AgentOS|\bCI\b|\bagent\b|bản \d+\/\d+|run \d+\/\d+/i);
    // Provenance keeps its meaning: where it comes from and as of when, in Demo Mode without claiming to be real (review r3-2).
    expect(header).toContain("07/11/2026");
    expect(header).not.toMatch(/thật|\breal\b/i);
  });

  it("the overview shows no untranslated term from a real workflow name (vi)", () => {
    const run = DEMO_WORKERS.find((w) => w.instanceOf === "w_coordinator")!;
    open(run.id);
    expect(text(screen.getByRole("dialog"))).not.toMatch(/\bmonitor\b|\brequester\b|\bassignee\b|\bteam\b/i);
  });
});
