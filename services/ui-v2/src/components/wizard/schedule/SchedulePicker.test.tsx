import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { SchedulePicker } from "@/components/wizard/schedule/SchedulePicker";
import type { ScheduleValue } from "@/components/wizard/schedule/scheduleModel";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { previewScheduleDates: vi.fn(), previewScheduleDatesDraft: vi.fn() } }));

function Host({ workflowId, onValue }: { workflowId?: string; onValue?: (v: ScheduleValue) => void }) {
  const [value, setValue] = useState<ScheduleValue>({ cron: "0 7 * * *", timezone: "Asia/Ho_Chi_Minh" });
  return (
    <SchedulePicker value={value} workflowId={workflowId} defaultInputs={{ date_from: { relative: "M-1:SOM" } }}
      onChange={(v) => { setValue(v); onValue?.(v); }} />
  );
}

function renderPicker(props: { workflowId?: string; onValue?: (v: ScheduleValue) => void } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><Host {...props} /></QueryClientProvider>);
}

/** A contract `SchedulePreview` whose first firing is the back-compat head. */
function preview(firings: { at: string; resolved: Record<string, unknown> }[]) {
  return { resolved: firings[0]?.resolved ?? {}, next_fire: firings[0]?.at ?? "", timezone: "Asia/Ho_Chi_Minh", firings };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.previewScheduleDatesDraft).mockResolvedValue(preview([]));
});

describe("SchedulePicker (R-12)", () => {
  it("chọn mỗi tháng, mùng 3, 08:00 ⇒ cron 0 8 3 * * + múi giờ; mô tả tiếng Việt", async () => {
    const onValue = vi.fn();
    renderPicker({ onValue });
    fireEvent.change(screen.getByLabelText("Lặp lại"), { target: { value: "monthly" } });
    fireEvent.change(screen.getByLabelText("Ngày trong tháng"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Giờ chạy"), { target: { value: "08:00" } });
    expect(onValue).toHaveBeenLastCalledWith({ cron: "0 8 3 * *", timezone: "Asia/Ho_Chi_Minh" });
    expect(screen.getByText("Mùng 3 hằng tháng lúc 08:00 (Asia/Ho_Chi_Minh)")).toBeTruthy();
    expect(screen.getByText(/không chạy chồng/)).toBeTruthy();
    expect(api.previewScheduleDates).not.toHaveBeenCalled();
  });

  it("chưa có quy trình (trước kích hoạt) ⇒ vẫn xem trước 3 lần qua route không cần quy trình", async () => {
    vi.mocked(api.previewScheduleDatesDraft).mockResolvedValue(preview([
        { at: "2026-11-01T07:00:00+07:00", resolved: {} },
        { at: "2026-11-02T07:00:00+07:00", resolved: {} },
        { at: "2026-11-03T07:00:00+07:00", resolved: {} },
    ]));
    renderPicker();
    expect(await screen.findByText("Thứ Hai, 02/11/2026 07:00")).toBeTruthy();
    expect(screen.getByText("Chủ nhật, 01/11/2026 07:00")).toBeTruthy();
    expect(screen.getByText("Thứ Ba, 03/11/2026 07:00")).toBeTruthy();
    expect(api.previewScheduleDatesDraft).toHaveBeenCalledWith({
      cron_expression: "0 7 * * *", timezone: "Asia/Ho_Chi_Minh", default_inputs: { date_from: { relative: "M-1:SOM" } }, count: 3,
    });
    expect(api.previewScheduleDates).not.toHaveBeenCalled();
  });

  it("có quy trình ⇒ server xem trước (cron + múi giờ + ngày tương đối, xin 3 lần) và hiện ngày đã giải", async () => {
    vi.mocked(api.previewScheduleDates).mockResolvedValue(preview([
        { at: "2026-11-03T08:00:00+07:00", resolved: { date_from: "01/10/2026" } },
        { at: "2026-12-03T08:00:00+07:00", resolved: { date_from: "01/11/2026" } },
        { at: "2027-01-03T08:00:00+07:00", resolved: { date_from: "01/12/2026" } },
    ]));
    renderPicker({ workflowId: "wf_1" });
    fireEvent.change(screen.getByLabelText("Biểu thức cron"), { target: { value: "0 8 3 * *" } });
    expect(await screen.findByText("Thứ Ba, 03/11/2026 08:00")).toBeTruthy();
    expect(screen.getByText("date_from = 01/10/2026")).toBeTruthy();
    expect(screen.getAllByText(/date_from =/)).toHaveLength(3);
    await waitFor(() => expect(api.previewScheduleDates).toHaveBeenLastCalledWith("wf_1", {
      cron_expression: "0 8 3 * *", timezone: "Asia/Ho_Chi_Minh", default_inputs: { date_from: { relative: "M-1:SOM" } }, count: 3,
    }));
  });

  it("cron sai ⇒ báo ngay, không gọi xem trước", () => {
    renderPicker({ workflowId: "wf_1" });
    vi.mocked(api.previewScheduleDates).mockClear();
    fireEvent.change(screen.getByLabelText("Biểu thức cron"), { target: { value: "0 25 * *" } });
    expect(screen.getByText(/chưa hợp lệ/)).toBeTruthy();
    expect(screen.getByLabelText("Biểu thức cron").getAttribute("aria-invalid")).toBe("true");
    expect(api.previewScheduleDates).not.toHaveBeenCalledWith("wf_1", expect.objectContaining({ cron_expression: "0 25 * *" }));
  });

  it("đổi lịch liên tiếp ⇒ chỉ xem trước giá trị cuối, không một request mỗi lần đổi (review UI-14)", async () => {
    renderPicker();
    await waitFor(() => expect(api.previewScheduleDatesDraft).toHaveBeenCalledTimes(1));
    vi.mocked(api.previewScheduleDatesDraft).mockClear();
    for (const t of ["08:00", "09:00", "10:00", "11:00"]) {
      fireEvent.change(screen.getByLabelText("Giờ chạy"), { target: { value: t } });
    }
    await waitFor(() => expect(api.previewScheduleDatesDraft).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 400));
    expect(api.previewScheduleDatesDraft).toHaveBeenCalledTimes(1);
    expect(vi.mocked(api.previewScheduleDatesDraft).mock.calls[0][0].cron_expression).toBe("0 11 * * *");
  });
});
