/**
 * Test panel "Kho văn bản" (spec kb-v2-port T-16 / R-23) trên `/admin/settings`.
 *
 * Soi: nhóm + nguồn giá trị hiển thị đúng; lưu gửi đúng KIỂU (số là number, bật/tắt
 * là boolean); giá trị ngoài khoảng bị chặn sớm; mục đổi-khi-triển-khai không có ô
 * nhập; dòng DB hỏng được nói ra; lỗi 422 của server hiện lên.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { kbSettingsApi, settingInputError, type KbSetting } from "@/lib/adminKbSettingsApi";
import { KbSettingsPanel } from "@/components/admin/KbSettingsPanel";

vi.mock("@/lib/adminKbSettingsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminKbSettingsApi")>();
  return { ...actual, kbSettingsApi: { list: vi.fn(), set: vi.fn() } };
});

function row(p: Partial<KbSetting> & Pick<KbSetting, "key" | "kind" | "group" | "value">): KbSetting {
  return {
    env_key: `AGENTOS_${p.key.toUpperCase().replace(/\./g, "_")}`, source: "default", seed_value: p.value,
    seed_source: "default", read_only: false, minimum: null, maximum: null, min_exclusive: false,
    choices: [], max_len: null, unit: "", stored_raw: null, error: null, ...p,
  };
}

const ROWS: KbSetting[] = [
  row({ key: "kb.ocr.dpi", kind: "int", group: "ocr", value: 150, minimum: 36, maximum: 400, unit: "dpi" }),
  row({ key: "kb.ocr.enabled", kind: "bool", group: "ocr", value: true, source: "env" }),
  row({ key: "kb.rerank.backend", kind: "enum", group: "rerank", value: "off", choices: ["off", "vllm"] }),
  row({ key: "kb.rerank.base_url", kind: "str", group: "rerank", value: "http://rerank:8000/v1", read_only: true }),
  row({ key: "kb.faq.near_dup_tau", kind: "float", group: "ingest", value: 0.9, minimum: 0, maximum: 1,
    min_exclusive: true, source: "db", seed_value: 0.85 }),
  row({ key: "kb.ocr.max_pages", kind: "int", group: "ocr", value: 30, minimum: 1, maximum: 500,
    source: "invalid", stored_raw: "9999", error: "must be <= 500" }),
  row({ key: "kb.answer.evidence_gate_decision", kind: "bool", group: "answer", value: false }),
  row({ key: "kb.regression.max_cases_per_night", kind: "int", group: "answer", value: 300, minimum: 0, maximum: 300 }),
];

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><KbSettingsPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbSettingsApi.list).mockResolvedValue(ROWS);
  vi.mocked(kbSettingsApi.set).mockImplementation(async (key, value) => ({
    ...(ROWS.find((r) => r.key === key) as KbSetting), value, source: "db",
  }));
});

describe("KbSettingsPanel", () => {
  it("nhóm theo việc + nguồn giá trị + mục triển khai không có ô nhập", async () => {
    renderPanel();
    expect(await screen.findByText("Đọc PDF scan (OCR)")).toBeTruthy();
    expect(screen.getByText("Xếp hạng lại kết quả tìm kiếm")).toBeTruthy();
    expect(screen.getByText("Theo môi trường")).toBeTruthy();
    expect(screen.getByText("Đã lưu trên Portal")).toBeTruthy();
    expect(screen.getByText("http://rerank:8000/v1")).toBeTruthy();
    expect(screen.getByText("Đổi khi triển khai")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Lưu Endpoint xếp hạng lại" })).toBeNull();
  });

  it("công tắc model quyết định ở cổng bằng chứng có nhãn tiếng Việt, mặc định tắt (TD-0716)", async () => {
    renderPanel();
    expect(await screen.findByText("Dùng model quyết định ở cổng bằng chứng")).toBeTruthy();
    expect(screen.queryByText("kb.answer.evidence_gate_decision")).toBeNull();
  });

  it("trần ca kiểm chạy lại mỗi đêm có nhãn tiếng Việt (kb-learning-loop OQ-3)", async () => {
    renderPanel();
    expect(await screen.findByText("Số ca kiểm chạy lại tối đa mỗi đêm")).toBeTruthy();
    expect(screen.queryByText("kb.regression.max_cases_per_night")).toBeNull();
  });

  it("lưu số gửi number, không gửi chuỗi", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText("Độ phân giải ảnh trang"), { target: { value: "200" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Độ phân giải ảnh trang" }));
    await waitFor(() => expect(kbSettingsApi.set).toHaveBeenCalledWith("kb.ocr.dpi", 200));
    expect(await screen.findByText(/Đã lưu “Độ phân giải ảnh trang”/)).toBeTruthy();
  });

  it("ngoài khoảng ⇒ báo lỗi, nút Lưu tắt, không gọi API", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText("Độ phân giải ảnh trang"), { target: { value: "401" } });
    expect(screen.getByRole("alert").textContent).toContain("≤ 400");
    expect((screen.getByRole("button", { name: "Lưu Độ phân giải ảnh trang" }) as HTMLButtonElement).disabled).toBe(true);
    expect(kbSettingsApi.set).not.toHaveBeenCalled();
  });

  it("bật/tắt gửi boolean ngay", async () => {
    renderPanel();
    await screen.findByText("Đọc PDF scan bằng OCR");
    fireEvent.click(screen.getByLabelText("Bật", { selector: "#kb-setting-kb-ocr-enabled" }));
    await waitFor(() => expect(kbSettingsApi.set).toHaveBeenCalledWith("kb.ocr.enabled", false));
  });

  it("chọn backend + lỗi 422 của server hiện lên", async () => {
    vi.mocked(kbSettingsApi.set).mockRejectedValueOnce(new ApiError(422, "ERR", JSON.stringify({
      code: "VALIDATION_ERROR", detail: "Giá trị không hợp lệ: rerank base URL is not configured.",
    })));
    renderPanel();
    fireEvent.change(await screen.findByLabelText("Bộ xếp hạng lại"), { target: { value: "vllm" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Bộ xếp hạng lại" }));
    await waitFor(() => expect(kbSettingsApi.set).toHaveBeenCalledWith("kb.rerank.backend", "vllm"));
    expect(await screen.findByText(/base URL is not configured/)).toBeTruthy();
  });

  it("dòng DB hỏng được nói ra và lưu lại được", async () => {
    renderPanel();
    expect(await screen.findByText(/DB đang lưu “9999”/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Lưu Số trang OCR tối đa" }));
    await waitFor(() => expect(kbSettingsApi.set).toHaveBeenCalledWith("kb.ocr.max_pages", 30));
  });
});

describe("settingInputError", () => {
  it("cùng luật với server: nguyên, khoảng mở, danh sách", () => {
    const tau = ROWS[4];
    expect(settingInputError(tau, 0)).not.toBe("");
    expect(settingInputError(tau, 1)).toBe("");
    expect(settingInputError(ROWS[0], 150.5)).toBe("Cần một số nguyên.");
    expect(settingInputError(ROWS[2], "mock")).not.toBe("");
  });
});
