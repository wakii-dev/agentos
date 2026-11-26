import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FailedRunResolveDialog } from "@/components/approvals/FailedRunResolveDialog";
import { FAILED_RUN_NOTE_MAX, failedRunsApi, type FailedRunItem } from "@/lib/failedRunsApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/failedRunsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/failedRunsApi")>();
  return { ...actual, failedRunsApi: { list: vi.fn(), detail: vi.fn(), rerun: vi.fn(), resolve: vi.fn() } };
});

const ITEM: FailedRunItem = {
  id: 7, item_key: "TADS-67321", ticket_url: null, workflow_id: "wf", workflow_name: null, run_id: "run_f1",
  summary_code: "schema", summary_step: "s03a", summary_tool: null, hint_code: null, hint_system: null,
  hint_person: null, can_act: true, created_at: "2026-11-20T09:12:00Z", kind: "system",
};

function renderDialog() {
  const onClose = vi.fn();
  const onResolved = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FailedRunResolveDialog item={ITEM} onClose={onClose} onResolved={onResolved} />
    </QueryClientProvider>,
  );
  return { onClose, onResolved };
}

const noteBox = () => screen.getByRole("textbox", { name: /^Ghi chú/ });
const confirm = () => screen.getByRole("button", { name: "Xác nhận đã xử lý" });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(failedRunsApi.resolve).mockResolvedValue({
    id: 7, status: "resolved_manual", closed_by: "lead", closed_at: "2026-11-20T10:00:00Z",
  });
});

describe("FailedRunResolveDialog — «Đã xử lý tay» (R-5e)", () => {
  it("là hộp modal có tên theo mã ticket; ô ghi chú có nhãn + đánh dấu bắt buộc + giới hạn 500", () => {
    renderDialog();
    const dialog = screen.getByRole("dialog", { name: "Đã xử lý tay — TADS-67321" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(noteBox().getAttribute("maxlength")).toBe(String(FAILED_RUN_NOTE_MAX));
    expect(screen.getByText("(bắt buộc)")).toBeTruthy();
  });

  it("ghi chú trống hoặc toàn khoảng trắng ⇒ báo lỗi ở ô, KHÔNG gọi API", () => {
    renderDialog();
    fireEvent.click(confirm());
    expect(screen.getByRole("alert").textContent).toBe("Cần ghi chú, tối đa 500 ký tự.");
    expect(noteBox().getAttribute("aria-invalid")).toBe("true");
    fireEvent.change(noteBox(), { target: { value: "    " } });
    fireEvent.click(confirm());
    expect(failedRunsApi.resolve).not.toHaveBeenCalled();
  });

  it("có ghi chú ⇒ gửi bản đã trim, rồi báo onResolved(dòng)", async () => {
    const { onResolved } = renderDialog();
    fireEvent.change(noteBox(), { target: { value: "  Đã nhờ Monitor thêm PAT  " } });
    fireEvent.click(confirm());
    await waitFor(() => expect(failedRunsApi.resolve).toHaveBeenCalledWith(7, "Đã nhờ Monitor thêm PAT"));
    await waitFor(() => expect(onResolved).toHaveBeenCalledWith(ITEM));
  });

  it("đang gửi ⇒ nút khoá, chỉ gọi một lần dù bấm hai lần", async () => {
    let release: (v: unknown) => void = () => {};
    vi.mocked(failedRunsApi.resolve).mockReturnValue(new Promise((r) => { release = r; }) as never);
    renderDialog();
    fireEvent.change(noteBox(), { target: { value: "ok" } });
    fireEvent.click(confirm());
    const busy = await screen.findByRole("button", { name: "Đang lưu…" });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(busy);
    expect(failedRunsApi.resolve).toHaveBeenCalledTimes(1);
    release({ id: 7, status: "resolved_manual", closed_by: "lead", closed_at: "x" });
  });

  it("409 ⇒ lỗi hiện NGAY TRONG hộp, hộp không đóng, onResolved không gọi", async () => {
    vi.mocked(failedRunsApi.resolve).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      code: "RESOURCE_CONFLICT", reason: "failed_run_not_open", status: "resolved_manual",
      detail: "Lượt chạy lỗi này đã được xử lý hoặc đã có lượt mới thay thế.",
    })));
    const { onResolved, onClose } = renderDialog();
    fireEvent.change(noteBox(), { target: { value: "ok" } });
    fireEvent.click(confirm());
    expect((await screen.findByRole("alert")).textContent).toContain("đã được xử lý hoặc đã có lượt mới thay thế");
    expect(onResolved).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("Huỷ ⇒ onClose, không gọi API", () => {
    const { onClose } = renderDialog();
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(failedRunsApi.resolve).not.toHaveBeenCalled();
  });
});
