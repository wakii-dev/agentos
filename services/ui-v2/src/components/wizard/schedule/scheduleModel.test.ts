import { describe, expect, it } from "vitest";
import {
  cronFromFields, describeSchedule, fieldsFromCron, firingsFromPreview, formatFiring, isValidCron,
} from "@/components/wizard/schedule/scheduleModel";

describe("scheduleModel", () => {
  it("'Chạy mùng 3 hằng tháng 8 giờ' ⇒ cron 0 8 3 * * (R-12) và đọc ngược lại được", () => {
    const cron = cronFromFields({ kind: "monthly", time: "08:00", weekday: 1, day: 3 });
    expect(cron).toBe("0 8 3 * *");
    expect(fieldsFromCron(cron)).toMatchObject({ kind: "monthly", time: "08:00", day: 3 });
    expect(describeSchedule({ cron, timezone: "Asia/Ho_Chi_Minh" })).toBe("Mùng 3 hằng tháng lúc 08:00 (Asia/Ho_Chi_Minh)");
  });

  it("hằng ngày / hằng tuần; cron lạ ⇒ custom", () => {
    expect(cronFromFields({ kind: "daily", time: "07:30", weekday: 0, day: 1 })).toBe("30 7 * * *");
    expect(cronFromFields({ kind: "weekly", time: "09:05", weekday: 5, day: 1 })).toBe("5 9 * * 5");
    expect(fieldsFromCron("0 8 * * 1-5").kind).toBe("custom");
    expect(fieldsFromCron("*/15 * * * *").kind).toBe("custom");
  });

  it("isValidCron cùng luật server (5 phần, khoảng giá trị)", () => {
    expect(isValidCron("0 8 3 * *")).toBe(true);
    expect(isValidCron("0 24 * * *")).toBe(false);
    expect(isValidCron("0 8 * *")).toBe(false);
    expect(describeSchedule({ cron: "bad", timezone: "UTC" })).toMatch(/chưa hợp lệ/);
  });

  it("preview: dùng firings[] nếu server trả, không thì một lần bắn next_fire", () => {
    expect(firingsFromPreview({ next_fire: "2026-11-03T08:00:00+07:00", resolved: { date_from: "01/10/2026" } }))
      .toEqual([{ at: "2026-11-03T08:00:00+07:00", resolved: { date_from: "01/10/2026" } }]);
    expect(firingsFromPreview({ firings: [{ at: "a" }, { at: "b", resolved: { x: 1 } }, { nope: 1 }] }))
      .toEqual([{ at: "a", resolved: {} }, { at: "b", resolved: { x: 1 } }]);
    expect(formatFiring("2026-11-03T08:00:00+07:00")).toBe("Thứ Ba, 03/11/2026 08:00");
  });
});
