/**
 * Test khối "Ngân sách bài dạy" (Cấu hình nền tảng, teach-compose-v2 OQ-RF1-1): đọc cấu hình
 * của chuỗi, lưu một giá trị theo đúng chuỗi + khoá, chặn sớm giá trị ngoài khoảng, nêu lỗi backend.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import type { KbSetting } from "@/lib/adminKbSettingsApi";
import { teachLessonSettingsApi } from "@/lib/adminTeachLessonSettingsApi";
import { TeachLessonSettingsPanel } from "@/components/admin/TeachLessonSettingsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/adminTeachLessonSettingsApi", () => ({
  teachLessonSettingsApi: { get: vi.fn(), set: vi.fn() },
}));

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];

function row(key: string, value: number, extra: Partial<KbSetting> = {}): KbSetting {
  return {
    key, env_key: key === "teach.lesson.token_budget" ? "AGENTOS_TEACH_LESSON_TOKEN_BUDGET" : "AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN",
    group: "teach_lesson", kind: "int", value, source: "default", seed_value: value, seed_source: "default",
    read_only: false, minimum: key === "teach.lesson.token_budget" ? 10000 : 5,
    maximum: key === "teach.lesson.token_budget" ? 1000000000 : 10080, min_exclusive: false, choices: [],
    max_len: null, unit: key === "teach.lesson.token_budget" ? "tokens" : "min", stored_raw: null, error: null,
    ...extra,
  };
}

const VIEW = {
  tenant_id: "fptshop",
  settings: [row("teach.lesson.token_budget", 3000000), row("teach.lesson.idle_timeout_min", 60)],
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><TeachLessonSettingsPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

const BUDGET_LABEL = "Hạn mức token mỗi lượt dạy";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(teachLessonSettingsApi.get).mockResolvedValue(VIEW);
});

describe("TeachLessonSettingsPanel", () => {
  it("loads the settings of the selected tenant", async () => {
    renderPanel();
    expect(await screen.findByLabelText(BUDGET_LABEL)).toHaveProperty("value", "3000000");
    expect(screen.getByLabelText("Thời gian nghỉ kết thúc lượt dạy")).toHaveProperty("value", "60");
    expect(teachLessonSettingsApi.get).toHaveBeenCalledWith("fptshop");
  });

  it("saves one value for the tenant and key", async () => {
    vi.mocked(teachLessonSettingsApi.set).mockResolvedValue({
      tenant_id: "fptshop",
      settings: [row("teach.lesson.token_budget", 5000000, { source: "db" }), VIEW.settings[1]],
    });
    renderPanel();
    fireEvent.change(await screen.findByLabelText(BUDGET_LABEL), { target: { value: "5000000" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${BUDGET_LABEL}` }));
    await waitFor(() => expect(teachLessonSettingsApi.set).toHaveBeenCalledWith(
      "fptshop", "teach.lesson.token_budget", 5000000));
    expect(await screen.findByText(/Đã lưu “Hạn mức token mỗi lượt dạy” cho chuỗi fptshop/)).toBeTruthy();
  });

  it("blocks a value below the minimum before calling the server", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText(BUDGET_LABEL), { target: { value: "5" } });
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Phải ≥ 10000.");
    expect(screen.getByRole("button", { name: `Lưu ${BUDGET_LABEL}` })).toHaveProperty("disabled", true);
    expect(teachLessonSettingsApi.set).not.toHaveBeenCalled();
  });

  it("names a refused save instead of failing silently", async () => {
    vi.mocked(teachLessonSettingsApi.set).mockRejectedValue(new ApiError(422, "Unprocessable Entity",
      JSON.stringify({ detail: "Giá trị không hợp lệ: must be <= 1e+09." })));
    renderPanel();
    fireEvent.change(await screen.findByLabelText(BUDGET_LABEL), { target: { value: "20000" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${BUDGET_LABEL}` }));
    expect(await screen.findByText(/Giá trị không hợp lệ/)).toBeTruthy();
  });
});
