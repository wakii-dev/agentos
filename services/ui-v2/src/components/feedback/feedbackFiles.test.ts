/** platform-feedback R-5 (client): ≤ 5 tệp, ≤ 50 MB, loại theo settings — chặn trước khi gửi. */
import { describe, expect, it } from "vitest";
import { checkFiles, fileAccept, fileProblemMessage, isAllowedFile } from "@/components/feedback/feedbackFiles";
import type { FeedbackLimits } from "@/lib/feedbackTypes";

const LIMITS: FeedbackLimits = {
  max_files: 5, max_total_bytes: 50 * 1024 * 1024, max_description: 4000, max_reply: 4000, max_recording_seconds: 60,
  attachment_retention_days: 90, closed_retention_days: 30,
  allowed_types: ["image/png", "image/jpeg", "image/gif", "image/webp", "video/webm", "video/mp4", "text/plain", "application/json", ".log"],
};

function file(name: string, type: string, size = 10): File {
  const f = new File(["x"], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
}

describe("isAllowedFile", () => {
  it.each([
    ["a.png", "image/png", true],
    ["rec.webm", "video/webm;codecs=vp9", true],
    ["app.log", "", true],
    ["app.log", "application/octet-stream", true],
    ["data.json", "application/json", true],
    ["x.svg", "image/svg+xml", false],
    ["x.html", "text/html", false],
    ["x.exe", "application/x-msdownload", false],
    ["noext", "", false],
  ])("%s (%s) ⇒ %s", (name, type, expected) => {
    expect(isAllowedFile(file(name, type), LIMITS.allowed_types)).toBe(expected);
  });
});

describe("checkFiles", () => {
  it("5 tệp hợp lệ ⇒ null; tệp thứ 6 ⇒ too_many", () => {
    const five = Array.from({ length: 5 }, (_, i) => file(`${i}.png`, "image/png"));
    expect(checkFiles(five, LIMITS)).toBeNull();
    expect(checkFiles([...five, file("6.png", "image/png")], LIMITS)).toEqual({ kind: "too_many", max: 5 });
  });

  it("tổng > 50 MB ⇒ too_large (đúng 50 MB vẫn được)", () => {
    expect(checkFiles([file("a.webm", "video/webm", 50 * 1024 * 1024)], LIMITS)).toBeNull();
    expect(checkFiles([file("a.webm", "video/webm", 30 * 1024 * 1024), file("b.mp4", "video/mp4", 21 * 1024 * 1024)], LIMITS))
      .toEqual({ kind: "too_large", max: 50 * 1024 * 1024 });
  });

  it("loại lạ ⇒ type với tên tệp", () => {
    expect(checkFiles([file("a.png", "image/png"), file("evil.svg", "image/svg+xml")], LIMITS)).toEqual({ kind: "type", name: "evil.svg" });
  });

  it("câu cho người dùng", () => {
    expect(fileProblemMessage({ kind: "too_many", max: 5 })).toBe("Tối đa 5 tệp mỗi lần gửi.");
    expect(fileProblemMessage({ kind: "too_large", max: 50 * 1024 * 1024 })).toContain("50.0 MB");
    expect(fileProblemMessage({ kind: "type", name: "evil.svg" })).toContain("evil.svg");
  });

  it("accept = danh sách cho phép", () => {
    expect(fileAccept(LIMITS.allowed_types)).toBe(LIMITS.allowed_types.join(","));
  });
});
