/**
 * Bước "Chụp ảnh" trong màn Sửa các bước (spec recording-screenshot-evidence R-1 · R-8):
 * chèn sau một bước bất kỳ, sửa tên / vùng chụp / dấu nhận biết / vùng che, lỗi hiện
 * ngay tại dòng và chặn lưu, payload đúng hợp đồng `RECORDED_STEP_SCHEMA`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RecordingStudioEditPage } from "@/pages/RecordingStudioEdit";
import { recordingApi } from "@/lib/recordingApi";
import { api } from "@/lib/api";
import type { RecordingDetail, RecordingStep } from "@/lib/types";
import {
  fromRecording, insertAfter, makeScreenshot, maskText, screenshotIssues, setMaskText, setScreenshot, setSelector,
  toPayloadSteps,
} from "@/components/recording/stepEditorModel";

vi.mock("@/lib/recordingApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/recordingApi")>();
  return { ...actual, recordingApi: { ...actual.recordingApi, updateRecording: vi.fn() } };
});

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, recordingGet: vi.fn() } };
});

function step(seq: number, over: Partial<RecordingStep> = {}): RecordingStep {
  return {
    seq, action: "click", selectors: [{ strategy: "css", value: `#btn-${seq}` }], value: null,
    timeout_seconds: 10, dynamic: false, sensitive: false, description_auto: `Bấm nút ${seq}`, ...over,
  };
}

const DETAIL: RecordingDetail = {
  recording_id: "rec-1", skill_id: "skill-1", version: 3, status: "draft",
  recorded_steps: [step(0, { action: "navigate", url: "https://p.example/" }), step(1), step(2)],
};

describe("stepEditorModel — bước Chụp ảnh", () => {
  it("đề xuất tên chưa dùng + chụp cả trang, chèn ngay sau dòng được chọn", () => {
    const steps = fromRecording(DETAIL.recorded_steps);
    const first = insertAfter(steps, 0, makeScreenshot(steps));
    expect(first.map((s) => s.action)).toEqual(["navigate", "screenshot", "click", "click"]);
    expect(first[1]).toMatchObject({ name: "screenshot-1", scope: "full_page", selectors: [] });
    const second = insertAfter(first, 3, makeScreenshot(first));
    expect(second[4]).toMatchObject({ name: "screenshot-2" });
    expect(second[4]._id).not.toBe(first[1]._id);
  });

  it("bắt tên sai mẫu, tên trùng, và chụp một vùng mà thiếu dấu nhận biết", () => {
    // ĐỎ khi bỏ một luật: server từ chối khi lưu, hoặc hai ảnh cùng tên đè nhau khi đính kèm.
    let steps = fromRecording(DETAIL.recorded_steps);
    steps = insertAfter(steps, 0, makeScreenshot(steps));
    steps = insertAfter(steps, 1, makeScreenshot(steps));
    const [a, b] = [steps[1]._id, steps[2]._id];
    steps = setScreenshot(steps, a, { name: "Ảnh 1" });
    expect(screenshotIssues(steps).get(a)).toEqual(["name_pattern"]);
    steps = setScreenshot(steps, a, { name: "screenshot-2" });
    expect(screenshotIssues(steps).get(a)).toEqual(["name_duplicate"]);
    expect(screenshotIssues(steps).get(b)).toEqual(["name_duplicate"]);
    steps = setScreenshot(steps, a, { name: "ket-qua", scope: "element" });
    expect(screenshotIssues(steps).get(a)).toEqual(["selector_missing"]);
    steps = setSelector(steps, a, "#grid");
    expect(screenshotIssues(steps).size).toBe(0);
  });

  it("payload: chỉ `element` mang selector, vùng che trống bị lọc, seq đánh số lại", () => {
    let steps = fromRecording(DETAIL.recorded_steps);
    steps = insertAfter(steps, 2, makeScreenshot(steps));
    const id = steps[3]._id;
    steps = setSelector(steps, id, "#stale");
    steps = setMaskText(steps, id, ".col-phone\n");
    expect(maskText(steps[3])).toBe(".col-phone\n"); // dòng trống giữ lại khi đang gõ
    const full = toPayloadSteps(steps)[3];
    expect(full).toMatchObject({ seq: 3, action: "screenshot", name: "screenshot-1", scope: "full_page", selectors: [] });
    expect(full).toMatchObject({ mask: [{ strategy: "css", value: ".col-phone" }] });

    steps = setScreenshot(steps, id, { scope: "element" });
    steps = setMaskText(steps, id, "  ");
    const element = toPayloadSteps(steps)[3];
    expect(element.selectors).toEqual([{ strategy: "css", value: "#stale" }]);
    expect(element).not.toHaveProperty("mask");
  });
});

function renderEdit() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/recording-studio/skill-1/recordings/rec-1/edit"]}>
        <Routes>
          <Route path="/recording-studio/:skillId/recordings/:recordingId/edit" element={<RecordingStudioEditPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.recordingGet).mockResolvedValue(DETAIL);
  vi.mocked(recordingApi.updateRecording).mockResolvedValue({ ok: true });
});

describe("RecordingStudioEditPage — chèn bước Chụp ảnh (R-8)", () => {
  it("chèn sau bước 1, chọn chụp một vùng: lỗi hiện tại dòng và khoá Lưu cho tới khi có dấu nhận biết", async () => {
    renderEdit();
    fireEvent.click(await screen.findByRole("button", { name: "Chèn bước chụp ảnh sau bước 1" }));
    const row = screen.getByLabelText("Tên ảnh của bước 2").closest("li") as HTMLElement;
    expect(within(row).getByText("Chụp ảnh")).toBeTruthy();
    expect(within(row).getByText(/không chạy trên Cowork/)).toBeTruthy();

    fireEvent.change(within(row).getByLabelText("Tên ảnh của bước 2"), { target: { value: "promotion-voucher" } });
    fireEvent.change(within(row).getByLabelText("Vùng chụp của bước 2"), { target: { value: "element" } });
    expect(within(row).getByRole("alert").textContent).toMatch(/cần dấu nhận biết/);
    const save = screen.getByRole("button", { name: "Lưu thay đổi" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);

    fireEvent.change(within(row).getByLabelText("Dấu nhận biết vùng chụp của bước 2"), { target: { value: "#voucherGrid" } });
    fireEvent.change(within(row).getByLabelText("Vùng che của bước 2"), { target: { value: ".col-phone" } });
    expect(within(row).queryByRole("alert")).toBeNull();
    fireEvent.click(save);

    await waitFor(() => expect(recordingApi.updateRecording).toHaveBeenCalled());
    const body = vi.mocked(recordingApi.updateRecording).mock.calls[0][2];
    expect(body.recorded_steps?.map((s) => s.action)).toEqual(["navigate", "screenshot", "click", "click"]);
    expect(body.recorded_steps?.[1]).toMatchObject({
      seq: 1, name: "promotion-voucher", scope: "element",
      selectors: [{ strategy: "css", value: "#voucherGrid" }], mask: [{ strategy: "css", value: ".col-phone" }],
    });
  });

  it("hai bước chụp cùng tên ⇒ báo trùng, không lưu được", async () => {
    renderEdit();
    fireEvent.click(await screen.findByRole("button", { name: "Chèn bước chụp ảnh sau bước 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Chèn bước chụp ảnh sau bước 3" }));
    fireEvent.change(screen.getByLabelText("Tên ảnh của bước 4"), { target: { value: "screenshot-1" } });
    expect(screen.getAllByText("Tên ảnh này đã dùng cho một bước chụp khác.")).toHaveLength(2);
    expect((screen.getByRole("button", { name: "Lưu thay đổi" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Sửa lỗi ở các bước chụp ảnh trước khi lưu.")).toBeTruthy();
  });
});
