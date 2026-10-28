/**
 * Sub-tab Cấu hình → "Phạm vi" (spec kb-doc-faq-lifecycle v2 R-26): chỉ Quản trị (`kb.config`)
 * thêm / lưu trữ phạm vi; vai khác chỉ đọc. Lỗi server hiện câu của server.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ScopesTab } from "@/components/kb/ScopesTab";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbScope } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listScopes: vi.fn(), createScope: vi.fn(), patchScope: vi.fn() } };
});
const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

const scope = (over: Partial<KbScope> = {}): KbScope => ({
  id: 3, shared: false, business_unit: "longchau", label: "Nhà thuốc", aliases: ["NT"],
  source_department_codes: ["LC-NT"], status: "active", ...over,
});

function renderTab(rows: KbScope[] = [scope(), scope({ id: 1, shared: true, label: "Toàn FRT" })]) {
  vi.mocked(kbApi.listScopes).mockResolvedValue(rows);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ScopesTab /></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  caps.granted = new Set(["kb.admin", "kb.config"]);
});

describe("v2 R-26 — phạm vi chỉ Quản trị ghi", () => {
  it("R-48: không có kb.config ⇒ ghi chú chỉ đọc; biểu mẫu + nút lưu trữ HIỆN nhưng KHOÁ, không gọi API", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderTab();
    const table = await screen.findByRole("table", { name: /phạm vi áp dụng/ });
    expect(screen.getByTestId("kb-config-read-only")).toBeTruthy();
    for (const l of ["Tên phạm vi", "Ngành (business unit)", "Tên gọi khác", "Mã bộ phận (SSO)"]) {
      expect(screen.getByLabelText(l).matches(":disabled")).toBe(true);
    }
    const add = screen.getByRole("button", { name: /Thêm phạm vi/ });
    expect(add.matches(":disabled")).toBe(true);
    const archive = within(table).getByRole("button", { name: /Lưu trữ/ });
    expect(archive.matches(":disabled")).toBe(true);
    // Hàng dùng chung vẫn "Chỉ đọc" (không có nút).
    expect(within(table).getAllByText("Chỉ đọc")).toHaveLength(1);

    fireEvent.change(screen.getByLabelText("Tên phạm vi"), { target: { value: "Cửa hàng" } });
    fireEvent.submit(add.closest("form") as HTMLFormElement);
    fireEvent.click(archive);
    await new Promise((r) => setTimeout(r, 0));
    expect(kbApi.createScope).not.toHaveBeenCalled();
    expect(kbApi.patchScope).not.toHaveBeenCalled();
  });

  it("có kb.config ⇒ thêm phạm vi gửi tên gọi khác + mã bộ phận tách dấu phẩy", async () => {
    vi.mocked(kbApi.createScope).mockResolvedValue(scope({ id: 9 }));
    renderTab();
    fireEvent.change(await screen.findByLabelText("Tên phạm vi"), { target: { value: "Cửa hàng" } });
    fireEvent.change(screen.getByLabelText("Tên gọi khác"), { target: { value: "CH, shop" } });
    fireEvent.click(screen.getByRole("button", { name: /Thêm phạm vi/ }));
    await waitFor(() => expect(kbApi.createScope).toHaveBeenCalledWith({
      label: "Cửa hàng", business_unit: null, aliases: ["CH", "shop"], source_department_codes: [],
    }));
  });

  it("server từ chối (403 thiếu kb.config) ⇒ hiện câu của server, không câu chung chung", async () => {
    vi.mocked(kbApi.patchScope).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      detail: { error: "PERMISSION_DENIED", message_vi: "Cần quyền cấu hình (kb.config)." },
    })));
    renderTab([scope()]);
    fireEvent.click(await screen.findByRole("button", { name: "Lưu trữ" }));
    expect(await screen.findByText("Cần quyền cấu hình (kb.config).")).toBeTruthy();
  });
});
