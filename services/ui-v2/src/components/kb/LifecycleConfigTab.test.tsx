import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LifecycleConfigTab } from "@/components/kb/LifecycleConfigTab";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbCancelReason } from "@/lib/kbLifecycleTypes";

vi.mock("@/lib/kbLifecycleApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: {
      ...actual.kbLifecycleApi,
      listCancelReasons: vi.fn(), upsertCancelReason: vi.fn(), patchCancelReason: vi.fn(),
      listQualityThresholds: vi.fn(), upsertQualityThreshold: vi.fn(), patchQualityThreshold: vi.fn(),
      listLifecycleSettings: vi.fn(), putLifecycleSetting: vi.fn(),
    },
  };
});
vi.mock("@/lib/kbApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listCategories: vi.fn() } };
});
const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false, username: "kb.admin1" }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

const api = vi.mocked(kbLifecycleApi);

const reason = (over: Partial<KbCancelReason> = {}): KbCancelReason => ({
  id: 10, shared: true, code: "LOI_OCR", label: "Lỗi OCR", counts_for_ai: false, ocr_only: true,
  requires_note: false, ord: 1, status: "active", ...over,
});
const forbidden = () => new ApiError(403, "Forbidden", JSON.stringify({ code: "PERMISSION_DENIED", permission: "kb.admin" }));

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><LifecycleConfigTab /></QueryClientProvider>);
}
const section = (name: RegExp) => screen.findByRole("region", { name });

beforeEach(() => {
  vi.clearAllMocks();
  caps.granted = new Set(["kb.admin", "kb.config"]);
  vi.mocked(kbApi.listCategories).mockResolvedValue({ categories: [], count: 0, statuses: [] });
  api.listCancelReasons.mockResolvedValue({
    reasons: [reason(), reason({ id: 11, shared: false, code: "SAI_SO", label: "Sai số liệu", counts_for_ai: true, ocr_only: false })],
    total: 2, statuses: [], seeded_codes: [], always_active: "KHAC",
  });
  api.listQualityThresholds.mockResolvedValue({
    thresholds: [{ id: 5, shared: true, department_slug: null, metric: "M1", period: "week", max_ratio: 0.25, min_count: 50, status: "active" }],
    total: 1, periods: [], metric_pattern: "",
  });
  api.listLifecycleSettings.mockResolvedValue({
    settings: [{ id: 3, shared: true, department_slug: null, key: "ocr_sla_business_days", value: 2 }],
    total: 1, keys: ["ocr_sla_business_days", "expiry_notice_days", "daily_job_cron", "daily_job_timezone"],
    tenant_wide_keys: ["daily_job_cron", "daily_job_timezone"],
  });
});
afterEach(() => vi.restoreAllMocks());

describe("ADR-0097 — AgentOS không giữ dữ liệu phân quyền", () => {
  it("không còn mục “Thành viên phòng ban” (quyền đến từ SSO/IAM → Keycloak)", async () => {
    renderTab();
    await section(/Mã lý do huỷ/);
    expect(screen.queryByRole("region", { name: /Thành viên phòng ban/ })).toBeNull();
    expect(screen.queryByText(/Thành viên phòng ban/)).toBeNull();
  });

  it("API từ chối (403) ⇒ mục hiện câu chỉ đọc, không im lặng trống", async () => {
    api.listCancelReasons.mockRejectedValue(forbidden());
    renderTab();
    expect(await screen.findByText(/không có quyền xem mã lý do huỷ/)).toBeTruthy();
  });
});

describe("Mã lý do huỷ (D-7)", () => {
  it("mã dùng chung chỉ đọc ⇒ 'Tạo bản riêng' gửi POST cùng mã", async () => {
    api.upsertCancelReason.mockResolvedValue(reason({ id: 20, shared: false, label: "Lỗi nhận dạng" }));
    renderTab();
    const s = await section(/Mã lý do huỷ FAQ/);
    await userEvent.click(await within(s).findByRole("button", { name: "Tạo bản riêng của mã LOI_OCR" }));
    const form = within(s).getByRole("form", { name: /Tạo bản riêng của mã LOI_OCR/ });
    expect((within(form).getByLabelText("Mã") as HTMLInputElement).readOnly).toBe(true);
    const label = within(form).getByLabelText("Nhãn hiển thị");
    await userEvent.clear(label);
    await userEvent.type(label, "Lỗi nhận dạng");
    await userEvent.click(within(form).getByRole("button", { name: "Lưu mã lý do" }));
    expect(api.upsertCancelReason).toHaveBeenCalledWith(expect.objectContaining({ code: "LOI_OCR", label: "Lỗi nhận dạng", counts_for_ai: false }));
    expect(api.patchCancelReason).not.toHaveBeenCalled();
  });

  it("sửa bản riêng ⇒ PATCH không gửi code; lưu trữ ⇒ status archived", async () => {
    api.patchCancelReason.mockResolvedValue(reason({ id: 11, shared: false, code: "SAI_SO", status: "archived" }));
    renderTab();
    const s = await section(/Mã lý do huỷ FAQ/);
    await userEvent.click(await within(s).findByRole("button", { name: "Lưu trữ mã SAI_SO" }));
    expect(api.patchCancelReason).toHaveBeenCalledWith(11, { status: "archived" });
    await userEvent.click(within(s).getByRole("button", { name: "Sửa mã SAI_SO" }));
    await userEvent.click(within(s).getByRole("button", { name: "Lưu mã lý do" }));
    const body = api.patchCancelReason.mock.calls.at(-1)?.[1] as Record<string, unknown>;
    expect(body).not.toHaveProperty("code");
  });

  it("mã mới sai định dạng hoặc KHAC không ghi chú ⇒ lỗi kiểm", async () => {
    renderTab();
    const s = await section(/Mã lý do huỷ FAQ/);
    await userEvent.click(await within(s).findByRole("button", { name: "Thêm mã lý do" }));
    await userEvent.click(within(s).getByRole("button", { name: "Lưu mã lý do" }));
    expect(within(s).getByRole("alert").textContent).toMatch(/chữ HOA/);
    expect(api.upsertCancelReason).not.toHaveBeenCalled();
  });

  it("409 ROW_IS_SHARED từ server hiện trong biểu mẫu", async () => {
    api.upsertCancelReason.mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "ROW_IS_SHARED", message_vi: "Mã dùng chung chỉ đọc." },
    })));
    renderTab();
    const s = await section(/Mã lý do huỷ FAQ/);
    await userEvent.click(await within(s).findByRole("button", { name: "Thêm mã lý do" }));
    await userEvent.type(within(s).getByLabelText("Mã"), "moi_ma");
    await userEvent.type(within(s).getByLabelText("Nhãn hiển thị"), "Mới");
    await userEvent.click(within(s).getByRole("button", { name: "Lưu mã lý do" }));
    expect(await within(s).findByText("Mã dùng chung chỉ đọc.")).toBeTruthy();
  });
});

describe("Ngưỡng cảnh báo (§11.3)", () => {
  it("tạo bản riêng: % ⇒ 0..1, khoá chỉ số/kỳ giữ nguyên", async () => {
    api.upsertQualityThreshold.mockResolvedValue({ id: 6, shared: false, department_slug: null, metric: "M1", period: "week", max_ratio: 0.3, min_count: 50, status: "active" });
    renderTab();
    const s = await section(/Ngưỡng cảnh báo chất lượng AI/);
    await userEvent.click(await within(s).findByRole("button", { name: "Tạo bản riêng của ngưỡng M1" }));
    const pct = within(s).getByLabelText("Ngưỡng tối đa (%)");
    await userEvent.clear(pct);
    await userEvent.type(pct, "30");
    await userEvent.click(within(s).getByRole("button", { name: "Lưu ngưỡng" }));
    expect(api.upsertQualityThreshold).toHaveBeenCalledWith({
      metric: "M1", period: "week", max_ratio: 0.3, min_count: 50, department_slug: null,
    });
  });

  it("tỷ lệ ngoài 0–100 ⇒ lỗi kiểm", async () => {
    renderTab();
    const s = await section(/Ngưỡng cảnh báo chất lượng AI/);
    await userEvent.click(await within(s).findByRole("button", { name: "Thêm ngưỡng" }));
    await userEvent.type(within(s).getByLabelText("Ngưỡng tối đa (%)"), "150");
    await userEvent.click(within(s).getByRole("button", { name: "Lưu ngưỡng" }));
    expect(within(s).getByRole("alert").textContent).toMatch(/0 đến 100/);
    expect(api.upsertQualityThreshold).not.toHaveBeenCalled();
  });
});

describe("Thiết lập vòng đời (D-7)", () => {
  it("SLA OCR ngoài 1–30 ⇒ lỗi; hợp lệ ⇒ PUT số nguyên", async () => {
    api.putLifecycleSetting.mockResolvedValue({ id: 9, shared: false, department_slug: null, key: "ocr_sla_business_days", value: 3 });
    renderTab();
    const s = await section(/Thiết lập vòng đời/);
    const value = await within(s).findByLabelText("Giá trị");
    await userEvent.type(value, "45");
    await userEvent.click(within(s).getByRole("button", { name: "Lưu thiết lập" }));
    expect(within(s).getByRole("alert").textContent).toMatch(/1 đến 30/);
    await userEvent.clear(value);
    await userEvent.type(value, "3");
    await userEvent.click(within(s).getByRole("button", { name: "Lưu thiết lập" }));
    expect(api.putLifecycleSetting).toHaveBeenCalledWith("ocr_sla_business_days", { value: 3, department_slug: null });
    expect(await within(s).findByRole("status")).toBeTruthy();
  });

  it("khoá cả đơn vị (cron) ⇒ ô phòng ban bị khoá, cron sai ⇒ lỗi", async () => {
    renderTab();
    const s = await section(/Thiết lập vòng đời/);
    await userEvent.selectOptions(await within(s).findByLabelText("Thiết lập"), "daily_job_cron");
    expect((within(s).getByLabelText("Phòng ban (trống = cả đơn vị)") as HTMLInputElement).disabled).toBe(true);
    await userEvent.type(within(s).getByLabelText("Giá trị"), "5 0 * *");
    await userEvent.click(within(s).getByRole("button", { name: "Lưu thiết lập" }));
    expect(within(s).getByRole("alert").textContent).toMatch(/5 trường/);
  });
});

describe("Người nhận cảnh báo chất lượng AI (TD-2160)", () => {
  const withRecipients = (value: string[]) => api.listLifecycleSettings.mockResolvedValue({
    settings: [{ id: 4, shared: false, department_slug: null, key: "ai_quality_recipients", value }],
    total: 1, keys: ["ocr_sla_business_days", "ai_quality_recipients"],
    tenant_wide_keys: ["ai_quality_recipients"],
  });

  it("bắt đầu từ danh sách đang áp, thêm/bỏ từng người ⇒ PUT danh sách chữ thường", async () => {
    withRecipients(["ai.lead"]);
    api.putLifecycleSetting.mockResolvedValue({ id: 4, shared: false, department_slug: null, key: "ai_quality_recipients", value: ["qa.owner"] });
    renderTab();
    const s = await section(/Thiết lập vòng đời/);
    expect(await within(s).findByText("ai.lead")).toBeTruthy();
    await userEvent.selectOptions(within(s).getByLabelText("Thiết lập"), "ai_quality_recipients");
    expect((within(s).getByLabelText("Phòng ban (trống = cả đơn vị)") as HTMLInputElement).disabled).toBe(true);
    await userEvent.type(within(s).getByLabelText("Người nhận (tên đăng nhập)"), "QA.Owner");
    await userEvent.click(within(s).getByRole("button", { name: "Thêm người nhận" }));
    await userEvent.click(within(s).getByRole("button", { name: "Bỏ người nhận ai.lead" }));
    await userEvent.click(within(s).getByRole("button", { name: "Lưu thiết lập" }));
    expect(api.putLifecycleSetting).toHaveBeenCalledWith("ai_quality_recipients", { value: ["qa.owner"], department_slug: null });
    expect((await within(s).findByRole("status")).textContent).toMatch(/qa\.owner/);
  });

  it("tên sai định dạng hoặc trùng ⇒ lỗi tiếng Việt, không thêm", async () => {
    withRecipients(["ai.lead"]);
    renderTab();
    const s = await section(/Thiết lập vòng đời/);
    await userEvent.selectOptions(await within(s).findByLabelText("Thiết lập"), "ai_quality_recipients");
    const input = within(s).getByLabelText("Người nhận (tên đăng nhập)");
    await userEvent.type(input, "ai lead");
    await userEvent.click(within(s).getByRole("button", { name: "Thêm người nhận" }));
    expect(within(s).getByRole("alert").textContent).toMatch(/không phải tên đăng nhập hợp lệ/);
    await userEvent.clear(input);
    await userEvent.type(input, "AI.Lead");
    await userEvent.click(within(s).getByRole("button", { name: "Thêm người nhận" }));
    expect(within(s).getByRole("alert").textContent).toMatch(/đã có trong danh sách/);
    expect(api.putLifecycleSetting).not.toHaveBeenCalled();
  });

  it("không có kb.config ⇒ chỉ xem danh sách, không ô thêm người nhận", async () => {
    caps.granted = new Set(["kb.admin"]);
    withRecipients(["ai.lead", "qa.owner"]);
    renderTab();
    const s = await section(/Thiết lập vòng đời/);
    expect(await within(s).findByText("ai.lead, qa.owner")).toBeTruthy();
    expect(within(s).queryByRole("button", { name: "Thêm người nhận" })).toBeNull();
  });
});

describe("kb.config — chỉ quản trị nền tảng sửa cấu hình vòng đời (review pass 1)", () => {
  it("không có kb.config ⇒ cả ba mục chỉ xem: không nút thêm/sửa/lưu trữ, không biểu mẫu", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderTab();
    const reasons = await section(/Mã lý do huỷ/);
    await within(reasons).findByText("SAI_SO");
    expect(within(reasons).queryByRole("button", { name: /Thêm mã lý do/ })).toBeNull();
    expect(within(reasons).queryByRole("button", { name: /Sửa mã/ })).toBeNull();
    expect(within(reasons).getAllByRole("note")[0].textContent).toMatch(/kb\.config/);
    const thresholds = await section(/Ngưỡng cảnh báo/);
    expect(within(thresholds).queryByRole("button", { name: /Thêm ngưỡng/ })).toBeNull();
    expect(within(thresholds).queryByRole("button", { name: /Tạo bản riêng/ })).toBeNull();
    const settings = await section(/Thiết lập vòng đời/);
    await within(settings).findByRole("note");
    expect(within(settings).queryByRole("button", { name: /Lưu thiết lập/ })).toBeNull();
  });

  it("có kb.config ⇒ hiện nút sửa", async () => {
    renderTab();
    const reasons = await section(/Mã lý do huỷ/);
    expect(await within(reasons).findByRole("button", { name: /Thêm mã lý do/ })).toBeTruthy();
    expect(within(reasons).queryByRole("note")).toBeNull();
  });

  it("403 thiếu kb.config khi lưu ⇒ câu nêu đúng quyền kb.config", async () => {
    api.upsertCancelReason.mockRejectedValue(new ApiError(403, "Forbidden",
      JSON.stringify({ code: "PERMISSION_DENIED", permission: "kb.config" })));
    const user = userEvent.setup();
    renderTab();
    const reasons = await section(/Mã lý do huỷ/);
    await user.click(await within(reasons).findByRole("button", { name: /Thêm mã lý do/ }));
    await user.type(within(reasons).getByLabelText("Mã"), "moi_ma");
    await user.type(within(reasons).getByLabelText("Nhãn hiển thị"), "Mới");
    await user.click(within(reasons).getByRole("button", { name: /Lưu mã lý do/ }));
    expect(await within(reasons).findByText(/quyền cấu hình vòng đời \(kb\.config\)/)).toBeTruthy();
  });
});
