/**
 * Pure-machine workers are token-free (owner 2026-11-08: "con nào thuần máy không có AI thì token free đồng nghiệp"):
 * the Economy tab of an automation worker says "Đồng nghiệp miễn phí token" where a token figure would be, and no
 * automation worker ever shows a token number, in Demo or Live. Live Mode does not know the kind (the roster does not say), so there
 * nothing special is shown: no label, and N/A (the roster reports no tokens per worker).
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { mapWorker, type PortalWorker } from "@/adapters/liveMapping";
import type { Worker } from "@/domain/types";
import { useStore } from "@/engine/store";
import { setLocale, t } from "@/i18n";
import { EconomyTab } from "./EconomyTab";
import { ProductivityTab } from "./ProductivityTab";
import { tokenView } from "./EconomySections";
import { PROFILE_MSG } from "./messages";

const text = (el: Element | null) => el?.textContent ?? "";
const PERIOD = { from: "2026-10-01", to: "2026-10-31" };
const portal = (id: string, role: string, workflow: string): PortalWorker => ({
  worker_id: id, display_name: id, job_role: { id: "r", name: role }, org_unit: null, status: "active", delegation_level: 2,
  workflows: [{ id: "f", name: workflow } as PortalWorker["workflows"][number]], usage: null, open_issues: 0,
});
const LIVE_AUTOMATION = mapWorker(portal("live-auto", "Đồng bộ dữ liệu", "Đồng bộ đơn hàng"), 0, PERIOD);
const LIVE_AI = mapWorker(portal("live-ai", "Phân tích", "Tóm tắt báo cáo"), 1, PERIOD);

/** The token parts of the Economy tab: the token section and the mission-token row. */
function tokenText(w: Worker): string {
  render(<EconomyTab worker={w} />);
  const out = text(screen.getByTestId("token-economics")) + " | " + text(screen.getByTestId("model-mix"));
  cleanup();
  return out;
}

beforeEach(() => {
  setLocale("vi");
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  useStore.getState().reset();
});
afterEach(() => cleanup());

describe("token-free colleagues", () => {
  it("knows the kind only from evidence: Demo automation is token-free, Demo AI counts, Live is N/A and its kind not known", () => {
    for (const w of DEMO_WORKERS) expect(tokenView(w), w.id).toBe(w.kind === "automation" ? "free" : "count");
    // The roster does not say whether a worker uses a model: nothing is guessed from "Đồng bộ" or "Tóm tắt".
    expect([LIVE_AUTOMATION.kind, LIVE_AI.kind]).toEqual(["unknown", "unknown"]);
    expect([tokenView(LIVE_AUTOMATION), tokenView(LIVE_AI)]).toEqual(["na", "na"]);
  });

  it("shows every Demo automation worker as a token-free colleague, with no token number anywhere in its token parts", () => {
    const automation = DEMO_WORKERS.filter((w) => w.kind === "automation");
    expect(automation.length).toBeGreaterThan(0);
    const bad: string[] = [];
    for (const w of automation) {
      const s = tokenText(w);
      if (!s.includes(t(PROFILE_MSG.tokenFree))) bad.push(`${w.id}: no label`);
      if (/\d/.test(s)) bad.push(`${w.id}: a number in "${s}"`);
    }
    expect(bad).toEqual([]);
  });

  it("shows an AI worker its tokens, and never the token-free label", () => {
    const s = tokenText(DEMO_WORKERS.find((w) => w.kind === "ai")!);
    expect(s).toMatch(/\d/);
    expect(s).not.toContain(t(PROFILE_MSG.tokenFree));
  });

  it("in Live shows no token number and nothing special for an automation worker, and N/A for any worker", () => {
    for (const w of [LIVE_AUTOMATION, LIVE_AI]) {
      const s = tokenText(w);
      expect(s, w.id).not.toContain(t(PROFILE_MSG.tokenFree));
      expect(s, w.id).toContain("N/A");
      expect(s.split(" | ")[0], w.id).not.toMatch(/\d/);
    }
  });

  it("says it in both languages", () => {
    expect(PROFILE_MSG.tokenFree).toEqual({ vi: "Đồng nghiệp miễn phí token", en: "Token-free colleague" });
  });

  it("in Live claims no 'no language model', and every number the roster does not report is N/A, never $0 or 0", () => {
    const w = mapWorker({ ...portal("live-x", "Đồng bộ dữ liệu", "Đồng bộ đơn hàng"), usage: { runs_30d: 40, ok_rate: 0.95, last_run_at: null } }, 0, PERIOD);
    render(<EconomyTab worker={w} />);
    expect(text(screen.getByTestId("model-mix"))).not.toContain(t(PROFILE_MSG.noLlm));
    const salary = text(screen.getByTestId("salary-breakdown"));
    expect(salary).not.toMatch(/\$\s?0\b|0\s?\$/);
    expect(salary).toContain("N/A");
    cleanup();
    render(<ProductivityTab worker={w} />);
    const tab = text(screen.getByTestId("tab-productivity"));
    // Runs and the ok rate are the platform's (38 of 40); duration, hours, handoffs and the rest are not reported.
    expect(tab).toContain("38");
    expect(tab.match(/N\/A/g)?.length ?? 0).toBeGreaterThanOrEqual(5);
  });
});
