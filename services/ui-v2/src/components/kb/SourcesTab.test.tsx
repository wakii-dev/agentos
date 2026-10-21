import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SourcesTab } from "@/components/kb/SourcesTab";
import { kbSourceApi } from "@/lib/kbSourceApi";
import { kbApi } from "@/lib/kbApi";
import type { KbSource, KbSourceListResponse, KbSyncRun } from "@/lib/kbSourceTypes";

vi.mock("@/lib/kbSourceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbSourceApi")>();
  return {
    ...actual,
    kbSourceApi: {
      listSources: vi.fn(), listRuns: vi.fn(), syncNow: vi.fn(),
      patchSource: vi.fn(), createSource: vi.fn(), setCredential: vi.fn(),
    },
  };
});

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listScopes: vi.fn() } };
});

const RUN: KbSyncRun = {
  id: 11, source_id: 3, tenant_id: "fptshop", status: "partial", trigger: "manual",
  workflow_id: "kb-sync-3-11", since_cursor: null, next_cursor: null,
  counts: { new: 2, updated: 1, unchanged: 7, archived: 1, failed: 1, pending_remaining: 4 },
  errors: [{ external_id: "QMS-9", reason: "http", message: "Nguồn trả 500." }],
  error_code: null, started_by: "finance.lead",
  started_at: "2026-10-09T10:00:00Z", finished_at: "2026-10-09T10:02:00Z",
};

const SOURCE: KbSource = {
  id: 3, tenant_id: "fptshop", name: "QMS", kind: "connector",
  config: { base_url: "https://qms.example.com/api" },
  credential_ref: "api_cred:fptshop:kb_source.3:token", schedule: "0 2 * * *",
  status: "active", collection_name: "policy", created_by: "finance.lead",
  sync_cursor: "2026-10-08T00:00:00+00:00", last_synced_at: "2026-10-09T10:02:00Z",
  created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-09T10:02:00Z",
  last_run: RUN,
};

function listResponse(over: Partial<KbSourceListResponse> = {}): KbSourceListResponse {
  return { sources: [SOURCE], trusted_hosts_source: "default", ...over };
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <SourcesTab />
    </QueryClientProvider>,
  );
}

describe("Tab Nguồn đồng bộ", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(kbApi.listScopes).mockResolvedValue([
      { id: 2, tenant_id: "fptshop", business_unit: null, label: "FPTShop", aliases: [], source_department_codes: [], status: "active" },
    ] as never);
    vi.mocked(kbSourceApi.listSources).mockResolvedValue(listResponse());
    vi.mocked(kbSourceApi.listRuns).mockResolvedValue([RUN]);
  });

  it("hiện nguồn kèm báo cáo lần đồng bộ gần nhất (đếm theo kết cục)", async () => {
    renderTab();

    expect(await screen.findByText("QMS")).toBeTruthy();
    expect(screen.getByText(/#3 · connector · https:\/\/qms\.example\.com\/api/)).toBeTruthy();
    // Báo cáo: nhãn + số của từng kết cục, đúng tên trường snake_case của backend.
    expect(screen.getByText("Xong, có lỗi")).toBeTruthy();
    expect(screen.getByText("Thêm mới:")).toBeTruthy();
    expect(screen.getByText("Đã gỡ ở nguồn:")).toBeTruthy();
    // pending_remaining phải nhìn thấy được, không được im lặng.
    expect(screen.getByText(/Còn 4 bản ghi đã đổi chưa xử lý/)).toBeTruthy();
  });

  it("“Đồng bộ ngay” gọi API và mở nhật ký của đúng nguồn", async () => {
    vi.mocked(kbSourceApi.syncNow).mockResolvedValue({
      run_id: 12, workflow_id: "kb-sync-3-12", status: "running", source_id: 3,
    });
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: "Đồng bộ ngay" }));

    await waitFor(() => expect(kbSourceApi.syncNow).toHaveBeenCalledWith(3));
    expect(await screen.findByText(/Nhật ký đồng bộ · nguồn #3/)).toBeTruthy();
    await waitFor(() => expect(kbSourceApi.listRuns).toHaveBeenCalledWith(3));
  });

  it("nguồn đang tạm dừng thì KHÔNG cho đồng bộ (tránh 409 vô ích)", async () => {
    vi.mocked(kbSourceApi.listSources).mockResolvedValue(
      listResponse({ sources: [{ ...SOURCE, status: "paused" }] }),
    );
    renderTab();

    const button = await screen.findByRole("button", { name: "Đồng bộ ngay" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Tạm dừng")).toBeTruthy();
  });

  it("báo lỗi 409 khi nguồn đang đồng bộ, không im lặng", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbSourceApi.syncNow).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "SYNC_IN_PROGRESS", detail: "Nguồn này đang đồng bộ — chờ lần chạy hiện tại kết thúc." } })),
    );
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: "Đồng bộ ngay" }));

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/đang đồng bộ/)).toBeTruthy();
  });

  it("“Đồng bộ lại từ đầu” gửi reset_cursor", async () => {
    vi.mocked(kbSourceApi.patchSource).mockResolvedValue(SOURCE);
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: "Đồng bộ lại từ đầu" }));

    await waitFor(() => expect(kbSourceApi.patchSource).toHaveBeenCalledWith(
      3, { status: undefined, reset_cursor: true },
    ));
  });

  it("cảnh báo khi đang bật allowlist host nội bộ", async () => {
    vi.mocked(kbSourceApi.listSources).mockResolvedValue(
      listResponse({ trusted_hosts_source: "env" }),
    );
    renderTab();
    expect(await screen.findByText(/allowlist host nội bộ/)).toBeTruthy();
  });

  it("chưa có nguồn thì nói rõ, không để trống", async () => {
    vi.mocked(kbSourceApi.listSources).mockResolvedValue(listResponse({ sources: [] }));
    renderTab();
    expect(await screen.findByText("Chưa khai nguồn nào")).toBeTruthy();
  });
});

describe("Thêm nguồn — cấu hình JSON", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(kbApi.listScopes).mockResolvedValue([
      { id: 2, tenant_id: "fptshop", business_unit: null, label: "FPTShop", aliases: [], source_department_codes: [], status: "active" },
    ] as never);
    vi.mocked(kbSourceApi.listSources).mockResolvedValue(listResponse({ sources: [] }));
  });

  it("mẫu cấu hình nạp sẵn phạm vi đầu tiên (không ai phải nhớ scope id)", async () => {
    renderTab();
    const editor = await screen.findByLabelText("Cấu hình connector (JSON)");
    // Phạm vi về sau một nhịp (query riêng) ⇒ mẫu được điền lại khi có danh sách.
    await waitFor(() =>
      expect(JSON.parse((editor as HTMLTextAreaElement).value).defaults.scope_ids).toEqual([2]));
  });

  it("KHÔNG ghi đè cấu hình người dùng đang gõ khi danh sách phạm vi về sau", async () => {
    let resolveScopes: (value: unknown) => void = () => {};
    vi.mocked(kbApi.listScopes).mockReturnValue(
      new Promise((resolve) => { resolveScopes = resolve; }) as never);
    renderTab();
    const editor = await screen.findByLabelText("Cấu hình connector (JSON)");
    fireEvent.change(editor, { target: { value: '{"base_url":"https://mine.example.com"}' } });

    resolveScopes([{ id: 2, tenant_id: "fptshop", business_unit: null, label: "FPTShop", aliases: [], source_department_codes: [], status: "active" }]);

    await waitFor(() => expect(kbApi.listScopes).toHaveBeenCalled());
    expect((editor as HTMLTextAreaElement).value).toContain("mine.example.com");
  });

  it("thiếu tên nguồn thì không gọi API", async () => {
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: "Thêm nguồn" }));
    expect(await screen.findByText(/Nhập tên nguồn/)).toBeTruthy();
    expect(kbSourceApi.createSource).not.toHaveBeenCalled();
  });

  it("JSON sai cú pháp thì báo tại chỗ, không gọi API", async () => {
    renderTab();
    fireEvent.change(await screen.findByLabelText("Tên nguồn"), { target: { value: "QMS" } });
    fireEvent.change(screen.getByLabelText("Cấu hình connector (JSON)"), { target: { value: "{ not json" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm nguồn" }));

    // TD-0414: câu tiếng Việt cố định — KHÔNG nối chữ tiếng Anh của engine `JSON.parse`.
    expect(await screen.findByText(
      "Cấu hình chưa phải JSON hợp lệ — kiểm tra dấu ngoặc, dấu phẩy và dấu nháy kép.",
    )).toBeTruthy();
    expect(kbSourceApi.createSource).not.toHaveBeenCalled();
  });

  it("lỗi 422 của backend hiện theo TỪNG trường cấu hình", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbSourceApi.createSource).mockRejectedValue(
      new ApiError(422, "Unprocessable", JSON.stringify({
        detail: { error: "VALIDATION_ERROR", fields: { "defaults.scope_ids": "phải có ít nhất 1 phạm vi" } },
      })),
    );
    renderTab();
    fireEvent.change(await screen.findByLabelText("Tên nguồn"), { target: { value: "QMS" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm nguồn" }));

    expect(await screen.findByText(/phải có ít nhất 1 phạm vi/)).toBeTruthy();
    expect(screen.getByText("defaults.scope_ids")).toBeTruthy();
  });

  it("chọn xác thực nhưng để trống bí mật thì chặn trước khi gọi API", async () => {
    renderTab();
    fireEvent.change(await screen.findByLabelText("Tên nguồn"), { target: { value: "QMS" } });
    fireEvent.change(screen.getByLabelText("Cách xác thực"), { target: { value: "bearer" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm nguồn" }));

    expect(await screen.findByText(/phải nhập giá trị bí mật/)).toBeTruthy();
    expect(kbSourceApi.createSource).not.toHaveBeenCalled();
  });

  it("có bí mật thì tạo nguồn rồi lưu bí mật vào vault (không nằm trong cấu hình)", async () => {
    vi.mocked(kbSourceApi.createSource).mockResolvedValue(SOURCE);
    vi.mocked(kbSourceApi.setCredential).mockResolvedValue({
      source_id: 3, credential_ref: "api_cred:fptshop:kb_source.3:token",
    });
    renderTab();
    fireEvent.change(await screen.findByLabelText("Tên nguồn"), { target: { value: "QMS" } });
    fireEvent.change(screen.getByLabelText("Cách xác thực"), { target: { value: "bearer" } });
    fireEvent.change(screen.getByLabelText("Giá trị bí mật"), { target: { value: "s3cret" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm nguồn" }));

    await waitFor(() => expect(kbSourceApi.setCredential).toHaveBeenCalledWith(3, "bearer", "s3cret"));
    const sent = vi.mocked(kbSourceApi.createSource).mock.calls[0][0];
    expect(JSON.stringify(sent.config)).not.toContain("s3cret");
  });
});
