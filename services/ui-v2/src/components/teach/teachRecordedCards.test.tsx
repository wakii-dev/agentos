/**
 * Ba bề mặt mới của trang Dạy việc (spec `teach-recorded-workflow-e2e`):
 *   • "Chạy thử bước này" (R-6 · R-10): ĐẠT ⇒ ✅ + tối đa 5 dòng xem trước; KHÔNG ĐẠT ⇒ bước số N
 *     + cột thiếu có tên; bản ghi đổi ⇒ nhãn "chạy thử lại"; bước Ghi nói rõ không bao giờ gửi.
 *   • Thẻ kết quả lượt chạy (R-14): bảng số tất định luôn hiện; câu kể chỉ khi đã kiểm;
 *     link tải xin qua API có kiểm quyền.
 *   • Người nhận FPT Chat thêm (R-15): thêm/bỏ email, nói rõ L3 cần duyệt.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { TeachDeviceTestPanel } from "@/components/teach/TeachDeviceTestPanel";
import { TeachRunResultCard } from "@/components/teach/TeachRunResultCard";
import { TeachNotifyRecipients } from "@/components/teach/TeachNotifyRecipients";
import { deviceTestReplayApi, type DeviceTestReplay } from "@/lib/deviceTestReplayApi";
import { teachRunResultApi } from "@/lib/teachRunResultApi";

vi.mock("@/lib/deviceTestReplayApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/deviceTestReplayApi")>()),
  deviceTestReplayApi: { create: vi.fn(), get: vi.fn(), screenshot: vi.fn() },
}));
vi.mock("@/lib/teachRunResultApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/teachRunResultApi")>()),
  teachRunResultApi: { summary: vi.fn(), downloadUrl: vi.fn() },
}));

function Wrap({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <MemoryRouter><QueryClientProvider client={client}>{children}</QueryClientProvider></MemoryRouter>;
}

const BASE: DeviceTestReplay = {
  test_replay_id: "etr_1", teach_session_id: "ts_1", step_key: "s1", recording_id: "rec_1",
  recording_version: 2, param_schema_hash: "h", verdict: "pass", stale: false, created_at: "2026-10-22T00:00:00Z",
};

const panel = (onRun = vi.fn(), effect: "read" | "write" = "read") => (
  <TeachDeviceTestPanel testRef={{ testReplayId: "etr_1", verdict: "pass", seq: 3 }} testing={false} error={null}
    effect={effect} canTest inMap={false} onRun={onRun} />
);

describe("TeachDeviceTestPanel", () => {
  beforeEach(() => {
    vi.mocked(deviceTestReplayApi.get).mockReset();
  });

  it("ĐẠT ⇒ ✅ và tối đa 5 dòng xem trước", async () => {
    vi.mocked(deviceTestReplayApi.get).mockResolvedValue({
      ...BASE, preview: { columns: ["Số HĐ", "Tiền"], rows: [["1", 10], ["2", 20], ["3", 30], ["4", 40], ["5", 50], ["6", 60]] },
    });
    render(panel(), { wrapper: Wrap });
    expect(await screen.findByText("Chạy thử đạt")).toBeTruthy();
    expect(screen.getAllByRole("row")).toHaveLength(6); // 1 tiêu đề + 5 dòng
  });

  it("KHÔNG ĐẠT ⇒ bước số N, cột thiếu có tên; bản ghi đổi ⇒ chạy thử lại", async () => {
    vi.mocked(deviceTestReplayApi.get).mockResolvedValue({
      ...BASE, verdict: "fail", stale: true, fail_reason: "expectation_failed", failed_step_seq: 6,
      step_results: [{ seq: 6, action: "click", status: "failed", error: "selector not found", screenshot_object_key: "edge/x/failed-step.jpg" }],
      diff: { ok: false, required_columns: { ok: false, missing: ["Mã số thuế", "Ngày"] } },
    });
    render(panel(), { wrapper: Wrap });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("lỗi ở bước số 7");
    expect(alert.textContent).toContain("Thiếu cột kỳ vọng: Mã số thuế, Ngày");
    expect(screen.getByText(/Bản ghi đã đổi sau lần chạy thử/)).toBeTruthy();
  });

  it("KHÔNG ĐẠT ⇒ ảnh chụp bước lỗi tải QUA API (blob ⇒ object URL), có alt tiếng Việt, thu hồi khi rời", async () => {
    const blob = new Blob(["jpeg"], { type: "image/jpeg" });
    vi.mocked(deviceTestReplayApi.screenshot).mockResolvedValue(blob);
    const create = vi.fn(() => "blob:shot-1");
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
    vi.mocked(deviceTestReplayApi.get).mockResolvedValue({
      ...BASE, verdict: "fail", fail_reason: "step_failed", failed_step_seq: 6,
      step_results: [
        { seq: 5, action: "fill", status: "ok" },
        { seq: 6, action: "click", status: "failed", error: "selector not found", screenshot_object_key: "edge/x/failed-step.jpg" },
      ],
    });
    const { unmount } = render(panel(), { wrapper: Wrap });
    const image = await screen.findByAltText("Ảnh chụp màn hình lúc bước số 7 của bản ghi bị lỗi");
    await waitFor(() => expect(image.getAttribute("src")).toBe("blob:shot-1"));
    expect(deviceTestReplayApi.screenshot).toHaveBeenCalledWith("etr_1", 6);
    expect(create).toHaveBeenCalledWith(blob);
    unmount();
    expect(revoke).toHaveBeenCalledWith("blob:shot-1");
  });

  it("KHÔNG ĐẠT ⇒ bước số N + câu cho mã lỗi máy báo (TD-1157), không in mã thô", async () => {
    vi.mocked(deviceTestReplayApi.get).mockResolvedValue({
      ...BASE, verdict: "fail", fail_reason: "step_failed", failed_step_seq: 2,
      reason_code: "step_2_element_not_found",
      step_results: [{ seq: 2, action: "click", status: "failed", error: "step_2_element_not_found" }],
    });
    render(panel(), { wrapper: Wrap });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("lỗi ở bước số 3");
    expect(screen.getByTestId("device-test-cause").textContent).toBe(
      "Chi tiết: Không tìm thấy nút/ô trên trang — trang có thể đã đổi giao diện hoặc chưa tải xong.",
    );
    expect(alert.textContent).not.toContain("element_not_found");
  });

  it("KHÔNG ĐẠT mà máy không chụp ảnh ⇒ không gọi ảnh", async () => {
    vi.mocked(deviceTestReplayApi.screenshot).mockReset();
    vi.mocked(deviceTestReplayApi.get).mockResolvedValue({
      ...BASE, verdict: "fail", fail_reason: "timeout", step_results: [{ seq: 1, action: "goto", status: "failed" }],
    });
    render(panel(), { wrapper: Wrap });
    await screen.findByRole("alert");
    expect(screen.queryByTestId("device-test-screenshot")).toBeNull();
    expect(deviceTestReplayApi.screenshot).not.toHaveBeenCalled();
  });

  it("bước Ghi: nói rõ chạy thử dừng trước khi gửi; bấm ⇒ gọi onRun", async () => {
    vi.mocked(deviceTestReplayApi.get).mockResolvedValue(BASE);
    const onRun = vi.fn();
    render(panel(onRun, "write"), { wrapper: Wrap });
    expect(screen.getByText(/dừng TRƯỚC khi gửi/)).toBeTruthy();
    await screen.findByText("Chạy thử đạt");
    await userEvent.click(screen.getByRole("button", { name: /Chạy thử bước này/ }));
    expect(onRun).toHaveBeenCalledTimes(1);
  });
});

describe("TeachRunResultCard", () => {
  beforeEach(() => {
    vi.mocked(teachRunResultApi.summary).mockReset();
    vi.mocked(teachRunResultApi.downloadUrl).mockReset();
  });

  it("bảng số luôn hiện; câu kể bị giữ thì KHÔNG hiện", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", numbers: { counts: { matched: 470, mismatched: 10 } },
      narrative: "Có 999 dòng khớp", narrative_status: "held", artifacts: [],
    });
    render(<TeachRunResultCard runId="run_1" />, { wrapper: Wrap });
    expect(await screen.findByText("Khớp")).toBeTruthy();
    expect(screen.getByText("470")).toBeTruthy();
    expect(screen.queryByText("Có 999 dòng khớp")).toBeNull();
    expect(screen.getByText(/đã bị giữ lại/)).toBeTruthy();
  });

  it("tóm tắt có `results` ⇒ bảng kết quả trong thẻ: 'Kết luận' + trường chính (chat-run-result-tables)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", numbers: { counts: {} }, narrative: null, narrative_status: "none", artifacts: [],
      results: [{ step_id: "s1", title: "Kết luận", status: "succeeded", columns: ["check_id", "reason"],
        rows: [["paid", "Đơn đã thu đủ."]], row_count: 1, truncated: false, headline_column: "reason",
        key_columns: ["check_id"], column_labels: ["Kết quả kiểm", "Lý do"],
        value_labels: { check_id: { paid: "Đã thu đủ" } } }],
    });
    render(<TeachRunResultCard runId="run_1" />, { wrapper: Wrap });
    expect(await screen.findByText("Kết luận: Đơn đã thu đủ.")).toBeTruthy();
    expect(screen.getByText("Kết quả kiểm")).toBeTruthy();
    expect(screen.getByText("Đã thu đủ")).toBeTruthy();
  });

  it("thẻ xem trước mang `results` ⇒ vẽ ngay khi tóm tắt chưa về", async () => {
    vi.mocked(teachRunResultApi.summary).mockReturnValue(new Promise(() => {}));
    const card = { card: "run_result", run_id: "run_1", numbers: { counts: {} }, narrative_status: "none",
      results: [{ step_id: "s1", title: "Tổng", status: "succeeded", columns: ["Tổng đã thu"],
        rows: [[1500000]], row_count: 1, truncated: false }] };
    render(<TeachRunResultCard runId="run_1" card={card} />, { wrapper: Wrap });
    expect(await screen.findByRole("columnheader", { name: "Tổng đã thu" })).toBeTruthy();
    expect(screen.getByText("1.500.000")).toBeTruthy();
  });

  it("tóm tắt không có `results` ⇒ thẻ như cũ, không vùng bảng", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", numbers: { counts: { matched: 3 } }, narrative: null, narrative_status: "none", artifacts: [],
    });
    render(<TeachRunResultCard runId="run_1" />, { wrapper: Wrap });
    expect(await screen.findByText("Khớp")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Kết quả trong tin" })).toBeNull();
  });

  it("câu kể đã kiểm thì hiện; tải file xin link qua API", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", numbers: { counts: { matched: 3 } }, narrative: "3 dòng khớp.", narrative_status: "verified",
      artifacts: [{ artifact_id: 9, name: "ket-qua.xlsx" }],
    });
    vi.mocked(teachRunResultApi.downloadUrl).mockResolvedValue("https://minio.example/signed");
    // Review UI-10: tab mở NGAY trong cú bấm (trước khi API trả lời), link gán sau.
    const tab = { location: { href: "" }, opener: {} as unknown, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockImplementation(() => tab as unknown as Window);
    render(<TeachRunResultCard runId="run_1" />, { wrapper: Wrap });
    expect(await screen.findByText("3 dòng khớp.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Tải ket-qua.xlsx/ }));
    expect(open).toHaveBeenCalledWith("about:blank", "_blank");
    expect(tab.opener).toBeNull();
    await waitFor(() => expect(tab.location.href).toBe("https://minio.example/signed"));
    expect(tab.close).not.toHaveBeenCalled();
    expect(teachRunResultApi.downloadUrl).toHaveBeenCalledWith({ artifact_id: 9, name: "ket-qua.xlsx" });
    open.mockRestore();
  });

  it("mỗi file xem được có nút Xem trước cạnh Tải (#1727)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", numbers: { counts: { matched: 3 } }, narrative: null, narrative_status: "none",
      artifacts: [{ artifact_id: 9, name: "ket-qua.csv" }, { artifact_id: 10, name: "goc.zip" }],
    });
    vi.mocked(teachRunResultApi.downloadUrl).mockResolvedValue("https://files.test/kq?sig=1");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("ma,sl\nA1,5\n")));
    render(<TeachRunResultCard runId="run_1" />, { wrapper: Wrap });
    await userEvent.click(await screen.findByRole("button", { name: "Xem trước ket-qua.csv" }));
    expect(await screen.findByText("A1")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem trước goc.zip" })).toBeNull();
    expect(screen.getByRole("button", { name: /Tải goc.zip/ })).toBeTruthy();
  });

  it("không lấy được link ⇒ đóng tab đã mở và nói lỗi (không im lặng)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", numbers: { counts: { matched: 3 } }, narrative_status: "none",
      artifacts: [{ artifact_id: 9, name: "ket-qua.xlsx" }],
    });
    vi.mocked(teachRunResultApi.downloadUrl).mockRejectedValue(new Error("artifact_not_found"));
    const tab = { location: { href: "" }, opener: null, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockImplementation(() => tab as unknown as Window);
    render(<TeachRunResultCard runId="run_1" />, { wrapper: Wrap });
    await userEvent.click(await screen.findByRole("button", { name: /Tải ket-qua.xlsx/ }));
    await waitFor(() => expect(tab.close).toHaveBeenCalled());
    expect(await screen.findByText(/link tải file|artifact_not_found/)).toBeTruthy();
    open.mockRestore();
  });
});

describe("TeachNotifyRecipients", () => {
  it("thêm email hợp lệ (chuẩn hoá), bỏ được; có người nhận thêm ⇒ nói rõ cần duyệt L3", async () => {
    const onChange = vi.fn();
    const { rerender } = render(<TeachNotifyRecipients extras={[]} onChange={onChange} />);
    expect(screen.queryByTestId("teach-notify-l3")).toBeNull();
    await userEvent.type(screen.getByLabelText(/Thêm người nhận/), "Ke.Toan@CongTy.vn");
    await userEvent.click(screen.getByRole("button", { name: "Thêm" }));
    expect(onChange).toHaveBeenLastCalledWith(["ke.toan@congty.vn"]);
    rerender(<TeachNotifyRecipients extras={["ke.toan@congty.vn"]} onChange={onChange} />);
    expect(screen.getByTestId("teach-notify-l3").textContent).toContain("L3");
    await userEvent.click(screen.getByRole("button", { name: "Bỏ ke.toan@congty.vn" }));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });
});
