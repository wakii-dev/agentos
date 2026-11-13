/**
 * "Thử nếu như" on screen (spec R-25): two columns today | assumed, the forecast label always on (the DEMO switch
 * cannot hide it), every assumption with its value, the What-If limits, "Vượt ngân sách", the state in
 * `store.whatIf` (so a proposal's prefill arrives filled in), "Xem hai tương lai", and Live's N/A.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { setLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { EconomyPanel } from "@/ui/EconomyPanel";
import { onlineWorkersOf } from "@/demo/backlog";

const store = () => useStore.getState();
const wrap = () => render(<MemoryRouter><EconomyPanel /></MemoryRouter>);
const section = () => screen.getByTestId("economy-what-if");
const n0 = onlineWorkersOf("finance").length;

beforeEach(() => {
  setLocale("vi");
  act(() => { store().setMode("demo"); store().closeWhatIf(); });
});
afterEach(() => {
  cleanup();
  act(() => { store().closeWhatIf(); store().setMode("demo"); });
});

describe("Thử nếu như (Demo)", () => {
  it("always says it is a forecast, whatever the DEMO switch says, and lists at least four assumptions with values", () => {
    expect(localStorage.getItem("living-enterprise.demo-labels")).not.toBe("on");
    wrap();
    const s = section();
    expect(within(s).getByTestId("what-if-forecast-label").textContent).toBe("Mô phỏng dự báo, không phải kết quả thực tế");
    expect(within(s).queryByTestId("demo-badge")).toBeNull();
    const rows = within(s).getAllByTestId(/^what-if-assumption-(?!value)/);
    expect(rows.length).toBeGreaterThanOrEqual(4);
    const values = within(s).getAllByTestId("what-if-assumption-value").map((e) => e.textContent ?? "");
    expect(values.filter((v) => v !== "N/A").length).toBeGreaterThanOrEqual(4);
    expect(values.join(" ")).not.toMatch(/NaN|Infinity|undefined/);
  });

  it("puts today's team and the assumed team side by side; a slider writes store.whatIf", () => {
    act(() => { store().openWhatIf({ groupId: "finance", workers: n0, capacity: 1, budgetUsd: 100_000 }); });
    wrap();
    const s = section();
    expect(within(s).getByTestId("what-if-now-head").textContent).toBe("Hiện tại");
    expect(within(s).getByTestId("what-if-next-head").textContent).toBe("Giả định");
    expect(within(s).getByTestId("what-if-next-workers").textContent).toContain("±0");
    act(() => { fireEvent.change(within(s).getByTestId("what-if-workers"), { target: { value: String(n0 + 2) } }); });
    expect(store().whatIf).toMatchObject({ groupId: "finance", workers: n0 + 2 });
    expect(within(section()).getByTestId("what-if-next-workers").textContent).toContain("+2");
    expect(within(section()).getByTestId("what-if-now-sla").textContent).toMatch(/^Trễ hạn 17:30/);
    expect(within(section()).getByTestId("what-if-next-sla").textContent).toMatch(/^Kịp 17:30/);
    expect(within(section()).getByTestId("what-if-next-throughput").textContent).toMatch(/hoá đơn\/giờ/);
  });

  it("warns 'Vượt ngân sách' when the assumed team costs more than the budget", () => {
    act(() => { store().openWhatIf({ groupId: "finance", workers: n0 + 2, capacity: 1, budgetUsd: 0 }); });
    wrap();
    expect(within(section()).getByTestId("what-if-over-budget").textContent).toMatch(/^Vượt ngân sách/);
    act(() => { fireEvent.change(within(section()).getByTestId("what-if-budget"), { target: { value: "100000" } }); });
    expect(within(section()).queryByTestId("what-if-over-budget")).toBeNull();
  });

  it("keeps the change inside the limits: at most 3 × n0 digital workers, capacity 0.5–2 ×", () => {
    act(() => { store().openWhatIf({ groupId: "finance", workers: 999, capacity: 9, budgetUsd: 0 }); });
    wrap();
    expect(within(section()).getByTestId("what-if-clamped")).toBeTruthy();
    expect(within(section()).getByTestId("what-if-workers-value").textContent).toBe(String(3 * n0));
    expect(within(section()).getByTestId("what-if-next-capacity").textContent).toBe("×2");
  });

  it("a prefilled What-If (the proposal's 'Thử nếu như') arrives open and filled in", () => {
    act(() => { store().openWhatIf({ groupId: "finance", workers: n0 + 2, capacity: 1, budgetUsd: 5_000 }); });
    wrap();
    expect(section().hasAttribute("open")).toBe(true);
    expect((within(section()).getByTestId("what-if-scope") as HTMLSelectElement).value).toBe("finance");
    expect(within(section()).getByTestId("what-if-workers-value").textContent).toBe(String(n0 + 2));
  });

  it("'Xem hai tương lai' opens the split view over the What-If", () => {
    wrap();
    act(() => { fireEvent.click(within(section()).getByTestId("what-if-split")); });
    expect(store().split).toBe(true);
    expect(store().whatIf).not.toBeNull();
  });
});

describe("Thử nếu như (Live, nothing read)", () => {
  it("shows N/A where the platform has no number, and says why", () => {
    act(() => { store().setMode("live"); });
    wrap();
    const s = section();
    expect(within(s).getByTestId("what-if-live-note")).toBeTruthy();
    expect(within(s).getByTestId("what-if-forecast-label")).toBeTruthy();
    for (const id of ["throughput", "clear"]) {
      expect(within(s).getByTestId(`what-if-now-${id}`).textContent).toBe("N/A");
      expect(within(s).getByTestId(`what-if-next-${id}`).textContent).toBe("N/A");
    }
    expect(within(s).getByTestId("what-if-payback").textContent).toContain("N/A");
    expect(within(s).getByTestId("what-if-next-sla").textContent).toBe("Chưa có mục tiêu SLA");
  });
});
