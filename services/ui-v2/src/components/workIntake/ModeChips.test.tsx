/**
 * work-intake #3322 — chip nơi làm: định danh là CẶP (mode, chain). Hub `frt` có hai chip "Khối văn phòng"
 * (mỗi chuỗi một chip, gọi tên chuỗi) không đè nhau; tenant một chuỗi thấy nhãn theo chuỗi (Shop / Nhà thuốc / Tiêm chủng / Lab).
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ModeChips } from "@/components/workIntake/ModeChips";
import { rowWorkplaceLabel, workplaceLabel } from "@/components/workIntake/workIntakeCopy";
import type { WorkIntakeWorkplaceOption } from "@/lib/workIntakeTypes";

const HUB: WorkIntakeWorkplaceOption[] = [
  { mode: "office", chain: "fptshop", chain_name: "FPTShop" },
  { mode: "office", chain: "long_chau", chain_name: "Long Châu" },
];
const LONG_CHAU: WorkIntakeWorkplaceOption[] = ["office", "longchau", "vaccine", "lab"].map((mode) => ({
  mode: mode as WorkIntakeWorkplaceOption["mode"], chain: "long_chau", chain_name: "Long Châu",
}));

describe("ModeChips", () => {
  it("hub: hai chip văn phòng khác nhau, chip theo cặp (mode, chain) sáng, bấm chip kia báo đúng cặp", () => {
    const onChange = vi.fn();
    render(<ModeChips options={HUB} mode="office" chain="long_chau" hasData={false} onChange={onChange} />);
    const fpt = screen.getByRole("button", { name: "Khối văn phòng FPTShop" });
    const lc = screen.getByRole("button", { name: "Khối văn phòng Long Châu" });
    expect([fpt.getAttribute("aria-pressed"), lc.getAttribute("aria-pressed")]).toEqual(["false", "true"]);
    fireEvent.click(lc);
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(fpt);
    expect(onChange).toHaveBeenCalledWith(HUB[0]);
  });

  it("chuỗi chưa chọn (phiếu mới) ⇒ chip đầu của chế độ sáng", () => {
    render(<ModeChips options={HUB} mode="office" chain={null} hasData={false} onChange={() => {}} />);
    expect(screen.getByRole("button", { name: "Khối văn phòng FPTShop" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Khối văn phòng Long Châu" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("tenant Long Châu: bốn chip, nhãn theo chuỗi", () => {
    render(<ModeChips options={LONG_CHAU} mode="lab" chain="long_chau" hasData={false} onChange={() => {}} />);
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Khối văn phòng", "Nhà thuốc Long Châu", "Tiêm chủng Long Châu", "Lab Long Châu",
    ]);
    expect(screen.getByRole("button", { name: "Lab Long Châu" }).getAttribute("aria-pressed")).toBe("true");
  });
});

describe("workplaceLabel", () => {
  it("ghép từ của chế độ với tên chuỗi; khối văn phòng chỉ gọi tên chuỗi ở hub", () => {
    expect(workplaceLabel({ mode: "office", chainName: "FPTShop" })).toBe("Khối văn phòng");
    expect(workplaceLabel({ mode: "office", chainName: "FPTShop", hub: true })).toBe("Khối văn phòng FPTShop");
    expect(workplaceLabel({ mode: "fptshop", chainName: "FPTShop" })).toBe("Shop FPTShop");
    expect(workplaceLabel({ mode: "longchau", chainName: "Long Châu" })).toBe("Nhà thuốc Long Châu");
    expect(workplaceLabel({ mode: "vaccine", chainName: "Long Châu" })).toBe("Tiêm chủng Long Châu");
    expect(workplaceLabel({ mode: "lab", chainName: "Long Châu" })).toBe("Lab Long Châu");
    expect(workplaceLabel({ mode: "lab" })).toBe("Lab");
  });

  it("dòng / phiếu: hub khi chuỗi khác tenant của phiếu", () => {
    const base = { workplace_mode: "office" as const, workplace_chain: "long_chau", workplace_chain_name: "Long Châu" };
    expect(rowWorkplaceLabel({ ...base, tenant_id: "frt" })).toBe("Khối văn phòng Long Châu");
    expect(rowWorkplaceLabel({ ...base, tenant_id: "long_chau" })).toBe("Khối văn phòng");
  });
});
