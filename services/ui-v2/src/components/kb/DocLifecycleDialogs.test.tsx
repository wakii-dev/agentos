import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { DocDatesDialog } from "@/components/kb/DocDatesDialog";
import { DocReuploadDialog } from "@/components/kb/DocReuploadDialog";
import { DocReplacementActions } from "@/components/kb/DocReplacementActions";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { ApiError } from "@/lib/http";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, getJob: vi.fn() } };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: {
      ...actual.kbLifecycleApi, editDates: vi.fn(), previewReupload: vi.fn(),
      confirmReupload: vi.fn(), confirmReplacement: vi.fn(), rejectReplacement: vi.fn(),
    },
  };
});

function doc(over: Partial<KbLifecycleDocument> = {}): KbLifecycleDocument {
  return {
    id: 7, doc_code: "QĐ-01", title: "Quy định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: null, mime_type: null,
    error_code: null, owner_contact: null, supersedes_id: null, version: 1,
    created_at: null, updated_at: null, collection_name: "policy",
    audience: [{ kind: "all" }], scopes: [], chunk_count: 3,
    lifecycle_status: "effective", serving: true, row_version: 4, display_code: "VB-2026-00007",
    ...over,
  };
}

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const dates = (d = doc()) => {
  const onChanged = vi.fn();
  wrap(<DocDatesDialog doc={d} onClose={vi.fn()} onChanged={onChanged} />);
  return { onChanged };
};

beforeEach(() => vi.clearAllMocks());

describe("UC11 — sửa ngày (BR-07)", () => {
  it("hết hiệu lực ≤ hôm nay bị chặn ở FE, không gọi API", async () => {
    dates();
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2020-01-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    expect(await screen.findByText("Ngày hết hiệu lực phải sau hôm nay.")).toBeTruthy();
    expect(kbLifecycleApi.editDates).not.toHaveBeenCalled();
  });

  it("chỉ gửi ngày đã đổi + row_version; báo trạng thái mới từ transition", async () => {
    vi.mocked(kbLifecycleApi.editDates).mockResolvedValue({
      result: { document_id: 7, transition: { document_id: 7, from: "effective", to: "pending_effective", retracted_faq: [], serving: false, journal_id: 1 } },
      document: doc({ lifecycle_status: "pending_effective" }),
    });
    const { onChanged } = dates();
    fireEvent.change(screen.getByLabelText(/^Hiệu lực từ/), { target: { value: "2999-01-01" } });
    expect(screen.getByText(/Văn bản sẽ rời tra cứu/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    await waitFor(() => expect(kbLifecycleApi.editDates).toHaveBeenCalledWith(7, {
      row_version: 4, effective_from: "2999-01-01",
    }));
    expect(await screen.findByText(/chuyển sang “Chờ hiệu lực”/)).toBeTruthy();
    expect(onChanged).toHaveBeenCalled();
  });

  it("v2 R-28: xoá ngày hiệu lực bị chặn ở FE, không gọi API", async () => {
    dates();
    fireEvent.change(screen.getByLabelText(/^Hiệu lực từ/), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    expect(await screen.findByText(/Ngày hiệu lực bắt buộc/)).toBeTruthy();
    expect(kbLifecycleApi.editDates).not.toHaveBeenCalled();
  });

  it("#2778 — văn bản bị thay thế: chỉ sửa ngày hết hiệu lực, được chọn ngày quá khứ", async () => {
    vi.mocked(kbLifecycleApi.editDates).mockResolvedValue({
      result: { document_id: 7, transition: null },
      document: doc({ lifecycle_status: "superseded", serving: false, effective_to: "2026-06-01" }),
    } as never);
    dates(doc({ lifecycle_status: "superseded", serving: false, effective_to: "2026-12-05" }));
    expect(screen.getByText(/chỉ sửa được ngày hết hiệu lực/)).toBeTruthy();
    expect((screen.getByLabelText(/^Hiệu lực từ/) as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByLabelText(/Bỏ ngày hết hiệu lực/)).toBeNull();
    expect(screen.getByText(/ngày đầu tiên văn bản không còn hiệu lực/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2026-06-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    await waitFor(() => expect(kbLifecycleApi.editDates).toHaveBeenCalledWith(7, {
      row_version: 4, effective_to: "2026-06-01",
    }));
    expect(await screen.findByText("Đã lưu ngày.")).toBeTruthy();
  });

  it("#2778 — văn bản bị thay thế, bản cũ không có ngày hiệu lực ⇒ vẫn lưu được ngày hết hiệu lực", async () => {
    vi.mocked(kbLifecycleApi.editDates).mockResolvedValue({
      result: { document_id: 7, transition: null },
      document: doc({ lifecycle_status: "superseded", serving: false, effective_from: null }),
    } as never);
    dates(doc({ lifecycle_status: "superseded", serving: false, effective_from: null, effective_to: null }));
    expect(screen.getByRole("heading", { name: "Sửa ngày hết hiệu lực" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2026-06-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    await waitFor(() => expect(kbLifecycleApi.editDates).toHaveBeenCalledWith(7, {
      row_version: 4, effective_to: "2026-06-01",
    }));
  });
  it("#2778 — văn bản bị thay thế: xoá trống ngày hết hiệu lực bị chặn ở FE", async () => {
    dates(doc({ lifecycle_status: "superseded", serving: false, effective_to: "2026-12-05" }));
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    expect(await screen.findByText(/không bỏ trống/)).toBeTruthy();
    expect(kbLifecycleApi.editDates).not.toHaveBeenCalled();
  });

  it("#2778 — văn bản bị thay thế: vẫn chặn ngày hết hiệu lực không sau ngày hiệu lực", async () => {
    dates(doc({ lifecycle_status: "superseded", serving: false, effective_to: "2026-12-05" }));
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2025-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    expect(await screen.findByText(/phải sau ngày hiệu lực/)).toBeTruthy();
    expect(kbLifecycleApi.editDates).not.toHaveBeenCalled();
  });

  it("403 LEAD_ONLY hiện nguyên câu server", async () => {
    vi.mocked(kbLifecycleApi.editDates).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      detail: { error: "LEAD_ONLY", message_vi: "Văn bản đang tra cứu — chỉ Cấp 2 được sửa ngày." },
    })));
    dates();
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2999-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngày" }));
    expect(await screen.findByText("Văn bản đang tra cứu — chỉ Cấp 2 được sửa ngày.")).toBeTruthy();
  });
});

describe("UC6 — tải lại tệp hai bước", () => {
  it("xem trước “Sẽ gỡ N FAQ…” rồi mới cho chọn tệp và xác nhận", async () => {
    vi.mocked(kbLifecycleApi.previewReupload).mockResolvedValue({
      confirm_required: true, active_faq: 5, manual_faq: 2,
      message_vi: "Sẽ gỡ 5 FAQ, trong đó 2 FAQ thêm thủ công.",
    });
    vi.mocked(kbLifecycleApi.confirmReupload).mockResolvedValue({
      confirm_required: false, job_id: "job_9",
      result: { document_id: 7, cleared_faq: [1], file_revision: 2, row_version: 5 },
    });
    vi.mocked(kbApi.getJob).mockResolvedValue({
      job_id: "job_9", document_id: 7, status: "ready", error_code: null,
      filename: "a.pdf", title: "a", created_at: null,
    });
    const onChanged = vi.fn();
    wrap(<DocReuploadDialog doc={doc({ serving: false })} onClose={vi.fn()} onChanged={onChanged} />);

    fireEvent.click(screen.getByRole("button", { name: "Xem trước ảnh hưởng" }));
    expect(await screen.findByText("Sẽ gỡ 5 FAQ, trong đó 2 FAQ thêm thủ công.")).toBeTruthy();
    const confirm = screen.getByRole("button", { name: "Xác nhận tải lại" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    const file = new File(["x"], "a.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Tệp mới"), { target: { files: [file] } });
    fireEvent.click(confirm);

    await waitFor(() => expect(kbLifecycleApi.confirmReupload).toHaveBeenCalledWith(7, 4, file));
    expect(await screen.findByText(/Đã xử lý xong tệp mới/)).toBeTruthy();
    expect(onChanged).toHaveBeenCalled();
  });

  it("409 DOCUMENT_SERVING ở bước xem trước — báo ngay, không mời chọn tệp", async () => {
    vi.mocked(kbLifecycleApi.previewReupload).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "DOCUMENT_SERVING", message_vi: "Văn bản đang tra cứu — không tải lại được." },
    })));
    wrap(<DocReuploadDialog doc={doc()} onClose={vi.fn()} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Xem trước ảnh hưởng" }));
    expect(await screen.findByText("Văn bản đang tra cứu — không tải lại được.")).toBeTruthy();
    expect(screen.queryByLabelText("Tệp mới")).toBeNull();
  });
});

describe("UC8 — xác nhận / từ chối thay thế", () => {
  const replacement = doc({
    supersedes_id: 3, replace_confirmed: false, serving: false,
    allowed_actions: ["replacement_confirm", "replacement_reject"],
  });

  it("xác nhận ⇒ hiện kết quả thật (cutover hoãn)", async () => {
    vi.mocked(kbLifecycleApi.confirmReplacement).mockResolvedValue({
      result: { outcome: "deferred", old_id: 3, new_id: 7, new_serving: false },
      document: replacement,
    });
    wrap(<DocReplacementActions doc={replacement} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /^Xác nhận văn bản mới .* thay văn bản cũ$/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Xác nhận thay văn bản cũ" }));
    await waitFor(() => expect(kbLifecycleApi.confirmReplacement).toHaveBeenCalledWith(7, 4));
    expect(await screen.findByText(/Cutover đang hoãn/)).toBeTruthy();
  });

  it("từ chối bắt buộc lý do", async () => {
    vi.mocked(kbLifecycleApi.rejectReplacement).mockResolvedValue({
      result: { document_id: 7, from: "pending_effective", to: "replace_rejected", retracted_faq: [], serving: false, journal_id: 2 },
      document: replacement,
    });
    wrap(<DocReplacementActions doc={replacement} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /^Từ chối để văn bản mới .* thay văn bản cũ$/ }));
    const submit = await screen.findByRole("button", { name: "Từ chối thay văn bản cũ" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Lý do từ chối/), { target: { value: "Sai văn bản cũ" } });
    fireEvent.click(submit);
    await waitFor(() => expect(kbLifecycleApi.rejectReplacement).toHaveBeenCalledWith(7, {
      reason: "Sai văn bản cũ", row_version: 4,
    }));
  });

  it("không phải bản thay thế chờ xác nhận ⇒ không có nút", () => {
    wrap(<DocReplacementActions doc={doc({ supersedes_id: 3, replace_confirmed: true })} onChanged={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /^Xác nhận văn bản mới .* thay văn bản cũ$/ })).toBeNull();
  });
});
