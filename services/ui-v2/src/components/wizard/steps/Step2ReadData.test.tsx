/**
 * Bước 2 của biểu mẫu phải là lối vào được của luồng dựng từ dữ liệu (show-me).
 *
 * Vì sao: bước 3 (`describe-columns` → `build-from-columns`) đọc file kết quả ở slot
 * `expected` và coi MỌI slot khác là đầu vào (`sampleSlotSelection`). Trước bản sửa:
 * (1) Portal không có chỗ nạp file vào slot `expected` ⇒ bước 3 luôn trả
 * `MISSING_EXPECTED_SAMPLE`; (2) bước 2 chỉ hiện slot `upload_*` nên file nạp ở trang
 * Dạy việc (slot = tên file) biến mất khỏi bước 2 dù bước 3 vẫn dùng.
 *
 * Đỏ khi gỡ bản sửa: bỏ `ExpectedResultUpload` ⇒ test 2 đỏ; đổi slot khác `expected` ⇒
 * test 2 đỏ; trả lại bộ lọc `upload_*` ⇒ test 1 đỏ; bỏ điều kiện cờ ⇒ test 3 đỏ.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Step2ReadData } from "@/components/wizard/steps/Step2ReadData";
import { api } from "@/lib/api";
import { teachApi } from "@/lib/teachApi";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, getIntake: vi.fn() } };
});
vi.mock("@/lib/teachApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/teachApi")>();
  return { ...actual, teachApi: { ...actual.teachApi, uploadSample: vi.fn() } };
});

const SAMPLES = {
  "hoadon.csv": { __slot__: "hoadon.csv", files: [{ filename: "hoadon.csv", columns: ["Số HĐ", "Tiền"] }] },
};

function renderStep(showMeEnabled: boolean, sample_columns: Record<string, unknown> = SAMPLES) {
  vi.mocked(api.getIntake).mockResolvedValue({ ok: true, data: { sample_columns } });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <Step2ReadData sessionId="ts_abc" recordings={[]} showMeEnabled={showMeEnabled} onBack={vi.fn()} onNext={vi.fn()} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("wizard bước 2 — lối vào dựng từ dữ liệu", () => {
  it("file nạp ở trang Dạy việc (slot = tên file) hiện là dữ liệu đầu vào", async () => {
    renderStep(false);
    expect(await screen.findByText("hoadon.csv")).toBeTruthy();
    expect(screen.queryByText("Không có file đầu vào cần tải lại.")).toBeNull();
  });

  it("cờ bật ⇒ nạp file kết quả vào ĐÚNG slot `expected` rồi đọc lại", async () => {
    vi.mocked(teachApi.uploadSample).mockResolvedValue({ slot: "expected", filename: "kq.csv", columns: ["Số HĐ"], rows: [] });
    renderStep(true);
    await screen.findByText("hoadon.csv");
    const file = new File(["Số HĐ\n1\n"], "kq.csv", { type: "text/csv" });
    await userEvent.upload(screen.getByLabelText("Chọn file kết quả mong đợi"), file);
    await waitFor(() => expect(teachApi.uploadSample).toHaveBeenCalledWith("ts_abc", file, "expected"));
    await waitFor(() => expect(api.getIntake).toHaveBeenCalledTimes(2));
  });

  it("cờ tắt ⇒ không có nút nạp file kết quả", async () => {
    renderStep(false);
    await screen.findByText("hoadon.csv");
    expect(screen.queryByRole("button", { name: /file kết quả mong đợi/ })).toBeNull();
  });

  it("file ở slot `expected` hiện ở khối kết quả, không lẫn vào đầu vào", async () => {
    renderStep(true, {
      ...SAMPLES,
      expected: { __slot__: "expected", files: [{ filename: "kq.csv", columns: ["Số HĐ"] }] },
    });
    expect(await screen.findByText("kq.csv")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Nạp lại file kết quả mong đợi" })).toBeTruthy();
  });
});
