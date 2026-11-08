import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { setLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { ASSUMPTIONS_KEY, vnDate } from "@/domain/assumptions";
import { useDemoLabels } from "@/ui/common";
import { AssumptionsSection } from "./AssumptionsSection";

const initial = useStore.getState();
const store = () => useStore.getState();
const input = (id: string) => screen.getByTestId(id) as HTMLInputElement;
const type = (id: string, value: string) => fireEvent.change(input(id), { target: { value } });
const openEditor = () => fireEvent.click(within(screen.getByTestId("assumptions-editor")).getByText("Nhập bảng"));

beforeEach(() => {
  localStorage.clear();
  useStore.setState(initial, true);
  useStore.setState({ assumptions: { history: [], current: null, corrupt: false } });
});
afterEach(() => { cleanup(); setLocale("vi"); localStorage.clear(); useStore.setState(initial, true); });

describe("AssumptionsSection", () => {
  it("Live: an empty table says every cell is N/A; saving version 1 makes it current, tagged and stored in this browser only", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    act(() => { store().setMode("live"); });
    render(<AssumptionsSection />);
    expect(screen.queryByTestId("assumptions-demo-note")).toBeNull();
    expect(screen.getByTestId("assumptions-current").textContent).toBe("Chưa có bản nào: mọi ô là N/A.");
    openEditor();
    type("assumption-slaTarget-finance", "17:30");
    type("assumption-delayRatePerHourUsd-finance", "42.5");
    type("assumption-teamCostUsdPerMonth-hr", "3000");
    type("assumption-setupCostUsdPerWorker", "1200");
    type("assumption-enteredByRole", "Giám đốc tài chính");
    fireEvent.click(screen.getByTestId("assumptions-save"));
    const cur = store().assumptions.current!;
    expect(cur).toMatchObject({
      version: 1, enteredByRole: "Giám đốc tài chính", slaTarget: { finance: "17:30" },
      delayRatePerHourUsd: { finance: 42.5 }, teamCostUsdPerMonth: { hr: 3000 }, setupCostUsdPerWorker: 1200,
    });
    expect(cur.savedAt).toBe(vnDate(Date.now()));
    expect(screen.getByTestId("assumptions-current-label").textContent).toBe(`theo giả định · bản 1 · ${cur.savedAt}`);
    expect(screen.getByTestId("assumptions-saved").textContent).toBe("Đã lưu bản 1");
    expect(JSON.parse(localStorage.getItem(ASSUMPTIONS_KEY)!)).toEqual([cur]);
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });

  it("the 'theo giả định' tag does not follow the DEMO-label switch", () => {
    act(() => { store().setMode("live"); useDemoLabels.setState({ show: false }); });
    render(<AssumptionsSection />);
    openEditor();
    type("assumption-enteredByRole", "CFO");
    type("assumption-delayRatePerHourUsd-hr", "10");
    fireEvent.click(screen.getByTestId("assumptions-save"));
    expect(screen.getByTestId("assumptions-current-label").textContent).toMatch(/^theo giả định · bản 1 · /);
  });

  it("an invalid cell is marked and blocks saving; the count is shown", () => {
    render(<AssumptionsSection />);
    openEditor();
    type("assumption-enteredByRole", "CFO");
    type("assumption-delayRatePerHourUsd-hr", "1.000");
    type("assumption-teamCostUsdPerMonth-legal", "12,5");
    expect(input("assumption-delayRatePerHourUsd-hr").getAttribute("aria-invalid")).toBe("true");
    expect(input("assumption-delayRatePerHourUsd-finance").getAttribute("aria-invalid")).toBeNull();
    expect((screen.getByTestId("assumptions-save") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("assumptions-invalid").textContent).toBe("2 ô chưa đúng");
    fireEvent.submit(screen.getByTestId("assumptions-form"));
    expect(store().assumptions.history).toEqual([]);
    type("assumption-delayRatePerHourUsd-hr", "1000");
    type("assumption-teamCostUsdPerMonth-legal", "");
    expect((screen.getByTestId("assumptions-save") as HTMLButtonElement).disabled).toBe(false);
  });

  it("the role is required", () => {
    render(<AssumptionsSection />);
    openEditor();
    type("assumption-delayRatePerHourUsd-hr", "10");
    expect((screen.getByTestId("assumptions-save") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("assumptions-invalid").textContent).toBe("Cần chức danh người nhập");
  });

  it("lists saved versions newest first with date and role; picking an older one makes it current and fills the form", () => {
    act(() => {
      store().setMode("live");
      store().saveAssumptions({ enteredByRole: "Kế toán trưởng", slaTarget: { finance: "16:00" }, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null }, Date.UTC(2026, 10, 7, 3));
      store().saveAssumptions({ enteredByRole: "Giám đốc", slaTarget: { finance: "17:30" }, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null }, Date.UTC(2026, 10, 8, 3));
    });
    render(<AssumptionsSection />);
    openEditor();
    const rows = within(screen.getByTestId("assumptions-history")).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent)).toEqual(["Bản 2 · 2026-11-08 · Giám đốcĐang dùng", "Bản 1 · 2026-11-07 · Kế toán trưởngDùng bản này"]);
    expect(input("assumption-slaTarget-finance").value).toBe("17:30");
    fireEvent.click(screen.getByRole("button", { name: "Dùng bản 1" }));
    expect(store().assumptions.current?.version).toBe(1);
    expect(screen.getByTestId("assumptions-current-label").textContent).toBe("theo giả định · bản 1 · 2026-11-07");
    openEditor(); // the form remounted on the picked version
    expect(input("assumption-slaTarget-finance").value).toBe("16:00");
    expect(input("assumption-enteredByRole").value).toBe("Kế toán trưởng");
  });

  it("Demo: says the scripted numbers are used", () => {
    render(<AssumptionsSection />);
    expect(store().mode).toBe("demo");
    expect(screen.getByTestId("assumptions-demo-note").textContent).toBe("Demo dùng số kịch bản; bảng này chỉ áp cho chế độ Trực tiếp.");
  });

  it("a corrupt stored table shows one line", () => {
    useStore.setState({ assumptions: { history: [], current: null, corrupt: true } });
    render(<AssumptionsSection />);
    expect(screen.getByTestId("assumptions-corrupt").textContent).toBe("Bảng đã lưu bị hỏng nên đã bỏ; mọi ô hiện N/A. Lưu bản mới để dùng lại.");
  });

  it("every cell has an accessible name in the active locale", () => {
    act(() => { setLocale("en"); });
    render(<AssumptionsSection />);
    expect(screen.getByLabelText("Delay rate (USD/hour) · Finance Reconciliation")).toBe(input("assumption-delayRatePerHourUsd-finance"));
    expect(screen.getByLabelText("Entered by (job title)")).toBe(input("assumption-enteredByRole"));
    expect(screen.getByLabelText("Setup cost of one digital worker (USD)")).toBe(input("assumption-setupCostUsdPerWorker"));
  });
});
