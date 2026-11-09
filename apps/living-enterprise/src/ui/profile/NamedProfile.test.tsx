/** A named person's card: the owner's facts and the department's digital workers under their own leads; no state, mission or invented figure. */
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { HEAD_OF_TECH_ID } from "@/demo/namedPeople";
import { DEMO_WORKERS } from "@/demo/workers";
import { useStore } from "@/engine/store";
import { setLocale } from "@/i18n";
import { WorkerProfilePanel } from "@/ui/WorkerProfilePanel";

const store = () => useStore.getState();

beforeEach(() => {
  setLocale("vi");
  store().setMode("demo");
  render(<WorkerProfilePanel />);
  act(() => store().selectWorker(HEAD_OF_TECH_ID));
});
afterEach(() => { act(() => store().selectWorker(null)); cleanup(); setLocale("vi"); });

describe("NamedProfile", () => {
  it("shows his name, title and the one line the owner gave", () => {
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Phạm Đăng Khôi");
    expect(screen.getByTestId("named-role").textContent).toContain("Giám đốc Công nghệ");
    expect(screen.getByTestId("human-responsibility").textContent).toBe("Người xây dựng nền tảng AgentOS");
  });

  it("lists the department's real digital workers, each under the lead who stays their supervisor", () => {
    const section = screen.getByTestId("named-department");
    const ids = DEMO_WORKERS.filter((w) => w.department === "it_ops").map((w) => w.id);
    expect(ids).toHaveLength(21);
    for (const id of ids) expect(within(section).getByTestId(`team-worker-${id}`)).toBeTruthy();
    expect(within(section).getByText("Trưởng nhóm AMS")).toBeTruthy();
  });

  it("has no state, no mission section, no camera button and no claim that he is illustrative", () => {
    for (const id of ["profile-state", "human-actions", "human-partners", "profile-focus", "human-illustrative"]) expect(screen.queryByTestId(id)).toBeNull();
    expect(screen.getByTestId("named-illustrative").textContent).toContain("nhân viên số");
    expect(screen.getByTestId("worker-profile").textContent).not.toMatch(/N\/A|không phải một người cụ thể/);
  });

  it("reads in English", () => {
    act(() => setLocale("en"));
    expect(screen.getByTestId("named-role").textContent).toContain("Chief Technology Officer");
    expect(screen.getByTestId("human-responsibility").textContent).toBe("Built the AgentOS platform");
  });
});
