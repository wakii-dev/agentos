/**
 * Tab "Chuỗi duyệt" — bộ chọn "Tách người duyệt" (spec kb-faq-admin-restore R-9).
 *
 * Chốt: quy tắc "4 mắt" là DỮ LIỆU của bước — ba giá trị lấy từ `sod_modes` backend
 * gửi kèm (không đánh lại trong FE), đổi giá trị = một PATCH `sod_mode` của đúng bước
 * đó; hàng dùng chung chỉ đọc. Gỡ bộ chọn (quay lại nút bật/tắt hai trạng thái) là đỏ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalStagesTab } from "@/components/kb/ApprovalStagesTab";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbApprovalStageRow } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: {
      ...actual.kbFaqApi,
      listApprovalStages: vi.fn(), patchApprovalStage: vi.fn(), createApprovalStage: vi.fn(),
    },
  };
});

const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

function row(over: Partial<KbApprovalStageRow> = {}): KbApprovalStageRow {
  return {
    id: 7, shared: false, category_id: null, category_slug: null, category_label: null,
    stage_key: "draft-review", label: "HR soạn", role: "hr.operator",
    granularity: "per_question", can_edit: true, ord: 10, status: "active",
    sod_mode: "off", ...over,
  };
}

function renderTab(rows: KbApprovalStageRow[]) {
  vi.mocked(kbFaqApi.listApprovalStages).mockResolvedValue({
    stages: rows, total: rows.length, warnings: [],
    granularities: ["per_question", "per_document"], statuses: ["active", "archived"],
    sod_modes: ["off", "no_prev_actor", "no_self_edit"],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ApprovalStagesTab />
    </QueryClientProvider>,
  );
}

describe("ApprovalStagesTab — bộ chọn tách người duyệt (R-9)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    caps.granted = new Set(["kb.admin", "kb.config"]);
  });

  it("bước của đơn vị có bộ chọn ba giá trị lấy từ dữ liệu, mặc định “Không yêu cầu”", async () => {
    renderTab([row()]);

    const select = await screen.findByLabelText("Quy tắc tách người duyệt ở bước HR soạn");
    expect((select as HTMLSelectElement).value).toBe("off");
    const options = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual([
      "Không yêu cầu", "Phải khác người bước trước", "Người soạn/sửa không tự gửi tiếp",
    ]);
  });

  it("chọn “4 mắt” ⇒ PATCH đúng `sod_mode` của đúng bước", async () => {
    vi.mocked(kbFaqApi.patchApprovalStage).mockResolvedValue(row({ sod_mode: "no_self_edit" }));
    renderTab([row()]);

    const select = await screen.findByLabelText("Quy tắc tách người duyệt ở bước HR soạn");
    fireEvent.change(select, { target: { value: "no_self_edit" } });

    await waitFor(() => expect(kbFaqApi.patchApprovalStage)
      .toHaveBeenCalledWith(7, { sod_mode: "no_self_edit" }));
  });

  it("lỗi khi lưu hiện thông báo tiếng Việt ngay dưới bộ chọn", async () => {
    vi.mocked(kbFaqApi.patchApprovalStage).mockRejectedValue(new Error("boom"));
    renderTab([row()]);

    const select = await screen.findByLabelText("Quy tắc tách người duyệt ở bước HR soạn");
    fireEvent.change(select, { target: { value: "no_prev_actor" } });

    expect(await screen.findByText(/cập nhật được quy tắc tách người|boom/)).toBeTruthy();
  });

  it("hàng dùng chung chỉ đọc: hiện nhãn, không có bộ chọn", async () => {
    renderTab([row({ shared: true, sod_mode: "no_self_edit" })]);

    expect(await screen.findByText("Người soạn/sửa không tự gửi tiếp")).toBeTruthy();
    expect(screen.queryByLabelText(/Quy tắc tách người duyệt/)).toBeNull();
  });
});

describe("ApprovalStagesTab — sửa chuỗi cần kb.config (review pass 1)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("chỉ có kb.admin (Cấp 1 / Cấp 2) ⇒ chuỗi chỉ xem: không biểu mẫu, không bộ chọn, không lưu trữ", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderTab([row()]);

    expect(await screen.findByText("HR soạn")).toBeTruthy();
    expect(screen.getByRole("note").textContent).toMatch(/kb\.config/);
    expect(screen.queryByRole("button", { name: /Lưu bước duyệt/ })).toBeNull();
    expect(screen.queryByLabelText("Quy tắc tách người duyệt ở bước HR soạn")).toBeNull();
    expect(screen.getByText("Không yêu cầu")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Lưu trữ bước/ })).toBeNull();
  });

  it("có kb.config ⇒ biểu mẫu và thao tác hiện", async () => {
    caps.granted = new Set(["kb.admin", "kb.config"]);
    renderTab([row()]);

    expect(await screen.findByRole("button", { name: /Lưu bước duyệt/ })).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Lưu trữ bước HR soạn/ })).toBeTruthy();
    expect(screen.queryByRole("note")).toBeNull();
  });
});
