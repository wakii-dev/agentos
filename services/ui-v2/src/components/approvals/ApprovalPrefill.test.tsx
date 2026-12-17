/**
 * Spec approval-card-prefill: ô điền sẵn đề xuất duy nhất (R-1, R-3, R-4, R-5) và dòng đọc
 * «Sửa dữ liệu khi duyệt» ở trang Nhật ký (R-9). Lựa chọn nạp từ server bị chặn mạng ở đây.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { approvalAmendmentsApi, keptPrefilled, type ApprovalEditableField } from "@/lib/approvalAmendments";
import { amendedSentence } from "@/lib/auditPayloadAmended";
import { describePayload } from "@/lib/auditPayload";
import type { Approval } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn() } };
});

const VACCINE: ApprovalEditableField = {
  name: "warehouse_ho_vaccine", type: "text", label: "Kho tổng Vaccine", required: false,
  value: "57002", has_options: true, suggested: ["57002"], prefilled: true,
};
const TYPE: ApprovalEditableField = {
  name: "shop_type", type: "text", label: "Loại cửa hàng", required: true,
  value: "VACCINE", has_options: true, suggested: ["VACCINE"], prefilled: true,
};
const PLAIN: ApprovalEditableField = { name: "bill", type: "text", label: "Tên in bill", required: false, value: "" };

const CARD = {
  approval_id: "ap_1", run_id: "run_1", step_id: "s02_approval", status: "pending",
  payload: { title: "[TADS-1] - SR-05.1 - Tạo kho và shop" },
  editable_inputs: [TYPE, VACCINE, PLAIN],
} as Approval;

function renderDialog(onDecide = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ApprovalDecisionDialog approval={CARD} onClose={vi.fn()} onDecide={onDecide} />
    </QueryClientProvider>,
  );
  return onDecide;
}

describe("approval-card-prefill — phiếu duyệt", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: [] });
  });

  it("R-4/R-8: Đồng ý không sửa gì ⇒ gửi ô điền sẵn (kể cả ô bắt buộc) và báo tên ở prefilled", () => {
    const onDecide = renderDialog();
    expect(screen.getAllByText("· Điền sẵn theo đề xuất")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).toHaveBeenCalledWith("approved", "",
      { shop_type: "VACCINE", warehouse_ho_vaccine: "57002" }, ["shop_type", "warehouse_ho_vaccine"]);
  });

  it("R-3: ô điền sẵn người duyệt đổi ⇒ là ô sửa thường, không còn trong prefilled", () => {
    const fields = [TYPE, VACCINE, PLAIN];
    expect(keptPrefilled(fields, { warehouse_ho_vaccine: "57000" })).toEqual({ shop_type: "VACCINE" });
    expect(keptPrefilled(fields, { warehouse_ho_vaccine: " 57002 " })).toEqual(
      { shop_type: "VACCINE", warehouse_ho_vaccine: "57002" });
    expect(keptPrefilled([PLAIN, { ...VACCINE, prefilled: false }], {})).toEqual({});
  });

  it("Từ chối ⇒ không gửi ô điền sẵn", () => {
    const onDecide = renderDialog();
    fireEvent.click(screen.getByRole("button", { name: /^Từ chối/ }));
    fireEvent.change(screen.getByRole("textbox", { name: /^Ghi chú/ }),
      { target: { value: "Sai thông tin shop, nhờ KSNH gửi lại." } });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    expect(onDecide).toHaveBeenCalledWith("rejected", "Sai thông tin shop, nhờ KSNH gửi lại.", undefined);
  });
});

describe("approval-card-prefill — trang Nhật ký (R-9)", () => {
  const changes = [
    { input: "short_name_2", label: "Tên viết tắt — shop 58993", old: "VX993", new: "VX993-MOI" },
    { input: "warehouse_ho_vaccine_2", label: "Kho tổng Vaccine — shop 58993", old: null, new: "57002" },
    ...Array.from({ length: 58 }, (_, i) => ({ input: `f${i}`, old: null, new: "x", prefilled: true })),
  ];

  it("ô người duyệt sửa có nhãn, cũ → mới; ô điền sẵn chỉ đếm", () => {
    expect(amendedSentence({ changes })).toBe(
      "Người duyệt sửa 2 ô: Tên viết tắt — shop 58993 (VX993 → VX993-MOI), "
      + "Kho tổng Vaccine — shop 58993 (trống → 57002) · Điền sẵn theo đề xuất: 58 ô");
  });

  it("sự kiện cũ không có nhãn ⇒ mã ô; quá 3 ô ⇒ «và K ô khác»", () => {
    const old = ["a", "b", "c", "d", "e"].map((n) => ({ input: n, old: "1", new: "2" }));
    expect(amendedSentence({ changes: old })).toBe("Người duyệt sửa 5 ô: a (1 → 2), b (1 → 2), c (1 → 2), và 2 ô khác");
    expect(amendedSentence({ changes: [] })).toBeNull();
  });

  it("describePayload dùng câu này cho approval.amended, sự kiện khác không đổi", () => {
    expect(describePayload({ step_id: "s02", changes }, 4, "approval.amended").sentence).toMatch(/^Người duyệt sửa 2 ô/);
    expect(describePayload({ step_id: "s02", changes }, 4, "run.completed").sentence).toBe("");
  });
});
