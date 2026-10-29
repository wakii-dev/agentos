/**
 * Spec run-form-options-datepicker R-5: trang chi tiết quy trình hiện kiểu dữ liệu của input
 * bằng tiếng Việt (`inputTypeLabel`), không in chuỗi máy (`string`, `file[]`).
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { WorkflowInputSummary } from "@/components/workflows/WorkflowStructure";
import type { WorkflowInput } from "@/lib/types";

describe("WorkflowInputSummary — nhãn kiểu tiếng Việt", () => {
  it("dịch kiểu và giữ hậu tố bắt buộc", () => {
    const inputs: WorkflowInput[] = [
      { name: "from_date", label: "Từ ngày", type: "date", required: true },
      { name: "files", label: "Hoá đơn", type: "file[]", required: false },
      { name: "note", type: "string" },
    ];
    render(<WorkflowInputSummary inputs={inputs} />);
    expect(screen.getByText("Ngày · Bắt buộc")).toBeTruthy();
    expect(screen.getByText("Nhiều tệp · Không bắt buộc")).toBeTruthy();
    expect(screen.getByText("Chữ · Không bắt buộc")).toBeTruthy();
    expect(screen.queryByText(/file\[\]|string/)).toBeNull();
  });

  it("input có nguồn lựa chọn ⇒ Danh sách chọn", () => {
    const input: WorkflowInput = {
      name: "leave_type", label: "Loại nghỉ", type: "string", required: true,
      "x-agentos-options-from": { server: "lc-leave", tool: "getLeaveTypes" },
    };
    render(<WorkflowInputSummary inputs={[input]} />);
    expect(screen.getByText("Danh sách chọn · Bắt buộc")).toBeTruthy();
  });
});
