/**
 * Lịch là dữ liệu (R-12) — biểu mẫu dự phòng (tần suất/giờ) và bảng kích hoạt (cron) là
 * HAI cách nhìn CÙNG một lịch trong `state.form`; reducer giữ chúng khớp (một luật).
 * Đỏ khi `FORM_CHANGED` quay lại chép patch thẳng (`{...form, ...patch}`).
 */
import { describe, expect, it } from "vitest";
import { initialTeachState, teachReducer } from "@/components/teach/teachReducer";

const change = (action: Parameters<typeof teachReducer>[1]) => action;

describe("lịch: tần suất/giờ ↔ cron", () => {
  it("biểu mẫu dự phòng chọn 'mỗi tháng lúc 08:00' ⇒ cron theo", () => {
    const state = teachReducer(initialTeachState, change({
      type: "FORM_CHANGED", patch: { scheduleFreq: "monthly", scheduleTime: "08:00" },
    }));
    expect(state.form.schedule.cron).toBe("0 8 1 * *");
  });

  it("bảng kích hoạt đặt cron đơn giản ⇒ tần suất/giờ đọc ngược; cron tuỳ biến ⇒ giữ ô cũ", () => {
    const weekly = teachReducer(initialTeachState, change({
      type: "FORM_CHANGED", patch: { schedule: { cron: "15 9 * * 2", timezone: "Asia/Ho_Chi_Minh" } },
    }));
    expect([weekly.form.scheduleFreq, weekly.form.scheduleTime]).toEqual(["weekly", "09:15"]);
    expect(weekly.formEdits.schedule).toBe(true);
    const custom = teachReducer(weekly, change({
      type: "FORM_CHANGED", patch: { schedule: { cron: "*/5 * * * *", timezone: "UTC" } },
    }));
    expect(custom.form.schedule).toEqual({ cron: "*/5 * * * *", timezone: "UTC" });
    expect(custom.form.scheduleFreq).toBe("weekly");
  });

  it("bản nháp lưu cron ⇒ HYDRATE nạp đúng cron đó", () => {
    const state = teachReducer(initialTeachState, {
      type: "HYDRATE", draft: { session_id: "s", form_draft: { scheduleMode: "auto", schedule: "0 8 3 * *" } },
    });
    expect(state.form.schedule.cron).toBe("0 8 3 * *");
    expect(state.form.scheduleFreq).toBe("monthly");
  });
});
