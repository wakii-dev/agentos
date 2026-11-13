import { describe, expect, it } from "vitest";

import {
  DEFAULT_SCHEDULE_CHOICE,
  type ScheduleChoice,
  describeSchedule,
  isValidTime,
  scheduleChosen,
  toScheduleSpec,
} from "./scheduleSpec";

const auto = (p: Partial<ScheduleChoice>): ScheduleChoice => ({
  ...DEFAULT_SCHEDULE_CHOICE,
  mode: "auto",
  ...p,
});

describe("isValidTime", () => {
  it("chấp nhận HH:MM hợp lệ, từ chối ngoài khoảng/sai dạng", () => {
    expect(isValidTime("08:00")).toBe(true);
    expect(isValidTime("23:59")).toBe(true);
    expect(isValidTime("0:05")).toBe(true);
    expect(isValidTime("24:00")).toBe(false);
    expect(isValidTime("08:60")).toBe(false);
    expect(isValidTime("8h")).toBe(false);
    expect(isValidTime("")).toBe(false);
  });
});

describe("toScheduleSpec", () => {
  it("thủ công → undefined (không gửi lịch)", () => {
    expect(toScheduleSpec(DEFAULT_SCHEDULE_CHOICE)).toBeUndefined();
  });

  it("giờ không hợp lệ → undefined dù mode auto", () => {
    expect(toScheduleSpec(auto({ time: "99:99" }))).toBeUndefined();
  });

  it("mỗi ngày → chỉ freq + time", () => {
    expect(toScheduleSpec(auto({ freq: "daily", time: "09:30" }))).toEqual({
      freq: "daily",
      time: "09:30",
    });
  });

  it("mỗi tuần → kèm dayOfWeek", () => {
    expect(toScheduleSpec(auto({ freq: "weekly", time: "07:00", dayOfWeek: 3 }))).toEqual({
      freq: "weekly",
      time: "07:00",
      dayOfWeek: 3,
    });
  });

  it("mỗi tháng đầu/cuối tháng → dayOfMonth first/last giữ nguyên", () => {
    expect(toScheduleSpec(auto({ freq: "monthly", time: "06:15", dayOfMonth: "first" }))).toEqual({
      freq: "monthly",
      time: "06:15",
      dayOfMonth: "first",
    });
    expect(toScheduleSpec(auto({ freq: "monthly", time: "06:15", dayOfMonth: "last" }))).toEqual({
      freq: "monthly",
      time: "06:15",
      dayOfMonth: "last",
    });
    expect(toScheduleSpec(auto({ freq: "monthly", time: "06:15", dayOfMonth: 15 }))).toEqual({
      freq: "monthly",
      time: "06:15",
      dayOfMonth: 15,
    });
  });
});

describe("describeSchedule", () => {
  it("thủ công", () => {
    expect(describeSchedule(DEFAULT_SCHEDULE_CHOICE)).toContain("khi anh chị bấm");
  });
  it("giờ chưa hợp lệ → nhắc chọn giờ", () => {
    expect(describeSchedule(auto({ time: "xx" }))).toContain("chọn giờ");
  });
  it("mỗi ngày / mỗi tuần / cuối tháng đọc được", () => {
    expect(describeSchedule(auto({ freq: "daily", time: "08:00" }))).toBe(
      "Tự động mỗi ngày lúc 08:00.",
    );
    expect(describeSchedule(auto({ freq: "weekly", time: "08:00", dayOfWeek: 1 }))).toContain(
      "Thứ Hai",
    );
    expect(describeSchedule(auto({ freq: "monthly", time: "08:00", dayOfMonth: "last" }))).toContain(
      "cuối tháng",
    );
  });
});

describe("scheduleChosen", () => {
  it("manual luôn chọn xong; auto cần giờ hợp lệ", () => {
    expect(scheduleChosen(DEFAULT_SCHEDULE_CHOICE)).toBe(true);
    expect(scheduleChosen(auto({ time: "08:00" }))).toBe(true);
    expect(scheduleChosen(auto({ time: "bad" }))).toBe(false);
  });
});
