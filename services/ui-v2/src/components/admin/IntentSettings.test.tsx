/**
 * Test khối "Định tuyến ý định" (Cấu hình nền tảng, TD-1964 / capability registry R2b): đọc
 * cấu hình của chuỗi, lưu chế độ ngôn ngữ (chọn) và khoảng cách tự chạy (số) theo đúng chuỗi +
 * khoá, chặn sớm số ngoài khoảng, nêu lỗi backend.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import type { KbSetting } from "@/lib/adminKbSettingsApi";
import { intentSettingsApi } from "@/lib/adminIntentSettingsApi";
import { IntentSettingsPanel } from "@/components/admin/IntentSettingsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/adminIntentSettingsApi", () => ({
  intentSettingsApi: { get: vi.fn(), set: vi.fn() },
}));

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];

const BASE = {
  env_key: "", group: "intent", source: "default" as const, seed_source: "default" as const,
  read_only: false, min_exclusive: false, max_len: null, unit: "", stored_raw: null, error: null,
};
const MODE: KbSetting = {
  ...BASE, key: "intent.card_language_mode", kind: "enum", value: "vi", seed_value: "vi",
  minimum: null, maximum: null, choices: ["vi", "en", "bilingual"],
};
const MARGIN: KbSetting = {
  ...BASE, key: "intent.effectful_margin", kind: "float", value: 0.02, seed_value: 0.02,
  minimum: 0, maximum: 0.5, choices: [],
};
const DECISION: KbSetting = {
  ...BASE, key: "intent.decision_enabled", kind: "bool", value: false, seed_value: false,
  minimum: null, maximum: null, choices: [],
};
const VIEW = { tenant_id: "fptshop", settings: [MODE, MARGIN, DECISION] };

const MODE_LABEL = "Ngôn ngữ thẻ năng lực cho mô hình quyết định";
const MARGIN_LABEL = "Khoảng cách tối thiểu để tự chạy quy trình thay vì hỏi lại";

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><IntentSettingsPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(intentSettingsApi.get).mockResolvedValue(VIEW);
  vi.mocked(intentSettingsApi.set).mockResolvedValue(VIEW);
});

describe("IntentSettingsPanel", () => {
  it("loads both settings of the selected tenant", async () => {
    renderPanel();
    expect(await screen.findByLabelText(MODE_LABEL)).toHaveProperty("value", "vi");
    expect(screen.getByLabelText(MARGIN_LABEL)).toHaveProperty("value", "0.02");
    expect(intentSettingsApi.get).toHaveBeenCalledWith("fptshop");
  });

  it("labels link domains and explains invalid routing settings before saving", async () => {
    const key = "intent.derive_hosts.jira";
    const label = "Tên miền được phép cho liên kết jira";
    const row: KbSetting = {
      ...BASE, key, kind: "str", value: "jira.example.com", seed_value: "",
      source: "invalid", stored_raw: "jira.example.com, /bad", error: "invalid domain",
      minimum: null, maximum: null, choices: [],
    };
    vi.mocked(intentSettingsApi.get).mockResolvedValue({ tenant_id: "fptshop", settings: [row] });
    renderPanel();

    const input = await screen.findByLabelText(label);
    expect(input).toHaveProperty("value", "jira.example.com");
    expect(screen.getByText(/Giá trị đã lưu.*không hợp lệ.*Hệ thống chỉ áp dụng giá trị hợp lệ/)).toBeTruthy();
    expect(screen.queryByText(/hệ thống dùng giá trị môi trường/i)).toBeNull();

    fireEvent.change(input, { target: { value: "jira.example.com, tickets.example.com" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${label}` }));
    await waitFor(() => expect(intentSettingsApi.set).toHaveBeenCalledWith(
      "fptshop", key, "jira.example.com, tickets.example.com"));
    expect(await screen.findByText(`Đã lưu “${label}” cho chuỗi fptshop.`)).toBeTruthy();
  });

  it("saves the language mode as a string", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText(MODE_LABEL), { target: { value: "bilingual" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${MODE_LABEL}` }));
    await waitFor(() => expect(intentSettingsApi.set).toHaveBeenCalledWith(
      "fptshop", "intent.card_language_mode", "bilingual"));
    expect(await screen.findByText(/Đã lưu “Ngôn ngữ thẻ năng lực/)).toBeTruthy();
  });

  it("saves the margin as a number", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText(MARGIN_LABEL), { target: { value: "0.05" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${MARGIN_LABEL}` }));
    await waitFor(() => expect(intentSettingsApi.set).toHaveBeenCalledWith(
      "fptshop", "intent.effectful_margin", 0.05));
  });

  it("blocks a margin above the maximum before calling the server", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText(MARGIN_LABEL), { target: { value: "0.9" } });
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Phải ≤ 0.5.");
    expect(screen.getByRole("button", { name: `Lưu ${MARGIN_LABEL}` })).toHaveProperty("disabled", true);
    expect(intentSettingsApi.set).not.toHaveBeenCalled();
  });

  it("turns the decision model on as a boolean, off by default", async () => {
    renderPanel();
    expect(await screen.findByText("Dùng mô hình quyết định để chọn việc")).toBeTruthy();
    const toggle = screen.getByRole("checkbox", { name: "Bật" });
    expect(toggle).toHaveProperty("checked", false);
    fireEvent.click(toggle);
    await waitFor(() => expect(intentSettingsApi.set).toHaveBeenCalledWith(
      "fptshop", "intent.decision_enabled", true));
  });

  it("names a refused save instead of failing silently", async () => {
    vi.mocked(intentSettingsApi.set).mockRejectedValue(new ApiError(422, "Unprocessable Entity",
      JSON.stringify({ detail: "Giá trị không hợp lệ: must be one of ['vi', 'en', 'bilingual']." })));
    renderPanel();
    fireEvent.change(await screen.findByLabelText(MODE_LABEL), { target: { value: "en" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${MODE_LABEL}` }));
    expect(await screen.findByText(/Giá trị không hợp lệ/)).toBeTruthy();
  });
});
