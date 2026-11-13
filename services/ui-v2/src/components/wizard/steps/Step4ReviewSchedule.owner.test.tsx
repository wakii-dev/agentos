/**
 * Biểu mẫu dự phòng cũng KHÔNG kích hoạt được khi chưa chọn nhân viên số phụ trách.
 *
 * Vì sao: cửa kích hoạt duy nhất (`POST /v2/setup/teach/{id}/activate` → cửa Dạy việc)
 * bắt buộc `worker_id` (ADR-0058; spec `v3-stage3-unblock` O-7). Trước lát T-12b, bước 4
 * của wizard không có bộ chọn chủ, nên người dùng xuất bản được quy trình **vô chủ** —
 * O-3 (quyền chạy) và O-4 (duyệt theo người được giao) khi ấy không có gì để đọc.
 *
 * Đỏ khi gỡ bản sửa: bỏ `ownerReady` khỏi `blockedReason` ⇒ test đầu tiên đỏ (nút bật
 * khi chưa chọn ai); bỏ `TeachOwnerPicker` khỏi bước 4 ⇒ cả hai test đỏ (không có radio).
 * Bộ chọn dùng CHUNG với trang Dạy việc nên cách xếp gợi ý đã được
 * `TeachActivatePanel.test.tsx` phủ — ở đây chỉ kiểm cổng của bước 4.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Step4ReviewSchedule } from "@/components/wizard/steps/Step4ReviewSchedule";
import type { OwnerCandidates } from "@/components/wizard/ownerCandidates";
import type { Worker } from "@/lib/workforceApi";

const AN_DOI_SOAT: Worker = {
  worker_id: "wk_1", display_name: "An Đối Soát", job_role: null, org_unit: null,
  owner_sub: null, manager_sub: null, visibility: "tenant", workplace: "cluster",
  delegation_level: 2, status: "active", workflows: [], usage: null, open_issues: 0,
  created_at: null, updated_at: null,
};

const OWNERS: OwnerCandidates = {
  candidates: [AN_DOI_SOAT], viewerGroups: ["finance.tax_lead"], loading: false, error: null,
  truncated: false, query: "", setQuery: () => {},
};

const SUMMARY = { schema_version: 1, overview: "Quy trình tạo 1 cột kết quả.", steps: ["Tính các cột kết quả"] };

function renderStep(overrides: Partial<Parameters<typeof Step4ReviewSchedule>[0]> = {}) {
  const setWorkerId = vi.fn();
  const onNext = vi.fn();
  const props = {
    name: "Đối soát sổ phụ MB", setName: vi.fn(),
    mode: "manual" as const, setMode: vi.fn(),
    freq: "daily" as const, setFreq: vi.fn(),
    time: "07:00", setTime: vi.fn(),
    workerId: "", setWorkerId, owners: OWNERS,
    summary: SUMMARY, scheduleLabel: "Chạy thủ công.", loadingSummary: false,
    onBack: vi.fn(), onNext,
  };
  const { rerender } = render(<Step4ReviewSchedule {...props} {...overrides} />);
  return { setWorkerId, onNext, props, rerender };
}

const activateButton = () => screen.getByRole("button", { name: /Kích hoạt nhân viên số/ });

describe("wizard bước 4 — chủ sở hữu là BẮT BUỘC", () => {
  it("chưa chọn nhân viên số ⇒ nút kích hoạt khoá và nói rõ lý do", () => {
    renderStep();
    expect(activateButton()).toHaveProperty("disabled", true);
    expect(screen.getByTestId("wizard-activate-blocked").textContent).toContain(
      "Hãy chọn nhân viên số phụ trách",
    );
  });

  it("chọn một nhân viên số ⇒ báo lên WizardFlow, nút mở ra và kích hoạt chạy", async () => {
    const user = userEvent.setup();
    const { setWorkerId, onNext, props, rerender } = renderStep();

    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    // Lựa chọn đi LÊN chủ state (WizardFlow) — bước 4 không giữ bản sao riêng
    // (rules §3.4 INV-1: không state song song).
    expect(setWorkerId).toHaveBeenCalledWith("wk_1");

    rerender(<Step4ReviewSchedule {...props} workerId="wk_1" />);
    expect(screen.queryByTestId("wizard-activate-blocked")).toBeNull();
    expect(activateButton()).toHaveProperty("disabled", false);
    await user.click(activateButton());
    expect(onNext).toHaveBeenCalledTimes(1);
  });

  it("chưa đặt tên ⇒ khoá, và nói đúng việc còn thiếu trước cả việc chọn chủ", () => {
    renderStep({ name: "  " });
    expect(activateButton()).toHaveProperty("disabled", true);
    expect(screen.getByTestId("wizard-activate-blocked").textContent).toContain("đặt tên");
  });

  it("chưa có bản quy trình đã dựng ⇒ khoá dù đã chọn chủ", () => {
    renderStep({ workerId: "wk_1", summary: null });
    expect(activateButton()).toHaveProperty("disabled", true);
    expect(screen.getByTestId("wizard-activate-blocked").textContent).toContain("bước 3");
  });

  it("không có nhân viên số nào ⇒ chỉ đường tạo, không để người dùng bế tắc", () => {
    renderStep({ owners: { ...OWNERS, candidates: [] } });
    expect(screen.getByText(/Chưa có nhân viên số nào để giao/)).toBeTruthy();
    expect(activateButton()).toHaveProperty("disabled", true);
  });

  it("danh sách lỗi ⇒ hiện lỗi thật, không im lặng khoá", () => {
    renderStep({
      owners: { ...OWNERS, candidates: [], error: "Không tải được danh sách nhân viên số." },
    });
    expect(screen.getByText("Không tải được danh sách nhân viên số.")).toBeTruthy();
  });

  // TD-0566: trình đọc màn hình đọc kèm LÝ DO khi tới nút đang khoá. Đỏ khi gỡ
  // `nextDescribedBy` (nút không trỏ tới dòng lý do nào).
  it("nút khoá trỏ aria-describedby tới đúng dòng lý do; mở khoá thì bỏ", () => {
    const { props, rerender } = renderStep();
    const describedBy = activateButton().getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy ?? "")?.textContent).toContain(
      "Hãy chọn nhân viên số phụ trách",
    );

    rerender(<Step4ReviewSchedule {...props} workerId="wk_1" />);
    expect(activateButton().getAttribute("aria-describedby")).toBeNull();
  });
});
