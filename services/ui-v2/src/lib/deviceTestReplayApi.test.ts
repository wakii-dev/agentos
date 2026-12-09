/**
 * TD-1157 — câu cho mã lỗi trình duyệt của lần chạy thử (`failureCodeLabel`). Đỏ khi một mã
 * tiện ích thật sự phát ra mất câu tiếng Việt, hoặc mã lạ bị nuốt thay vì hiện kèm mã.
 */
import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import { failReasonLabel, failureCodeLabel, testReplayCreateErrorMessage } from "@/lib/deviceTestReplayApi";

describe("failReasonLabel", () => {
  it("hướng dẫn cấp quyền ghi khi lần chạy thử bị từ chối", () => {
    expect(failReasonLabel("write_denied")).toBe(
      "Máy chưa có quyền ghi tệp. Trong Thiết bị, hãy liên kết lại máy với quyền “Ghi tệp trong thư mục được cấp”, rồi chạy thử lại.",
    );
  });
});

describe("failureCodeLabel", () => {
  it("mã đã biết ⇒ câu tiếng Việt, bỏ tiền tố bước và phần sau dấu hai chấm", () => {
    expect(failureCodeLabel("step_2_element_not_found")).toBe(
      "Không tìm thấy nút/ô trên trang — trang có thể đã đổi giao diện hoặc chưa tải xong.",
    );
    expect(failureCodeLabel("step_5_download_timeout")).toBe("Chờ quá lâu mà không thấy file tải về.");
    expect(failureCodeLabel("event_timeout")).toBe("Trang tải quá lâu (hết thời gian chờ).");
    expect(failureCodeLabel("replay_detached:target_closed")).toBe(
      "Mất kết nối với tab trình duyệt — giữ tab mở rồi chạy thử lại.",
    );
    expect(failureCodeLabel("reason_unparseable")).toBe("Máy báo lỗi nhưng mã lỗi không đọc được.");
    expect(failureCodeLabel("step_1_element_not_actionable:network_busy")).toMatch(/chưa sẵn sàng để thao tác/);
    // TD-2211: the extension's input read-back codes.
    expect(failureCodeLabel("step_3_date_readback_mismatch")).toMatch(/không giữ đúng ngày/);
    expect(failureCodeLabel("step_3_input_readback_mismatch")).toMatch(/không giữ đúng giá trị/);
  });

  it("mã lạ ⇒ câu chung kèm mã; vắng ⇒ không có câu", () => {
    expect(failureCodeLabel("step_3_selectors")).toBe("Lỗi trên máy khi chạy thử (mã: step_3_selectors).");
    expect(failureCodeLabel(null)).toBeNull();
    expect(failureCodeLabel("")).toBeNull();
  });
});

/** Mã 409 của `POST /devices/test-replays` ⇒ câu tiếng Việt nói lý do + việc cần cấp, không in mã thô. */

const conflict = (detail: unknown) => new ApiError(409, "Conflict", JSON.stringify({ detail }));

describe("testReplayCreateErrorMessage", () => {
  it("download_write_capability_missing ⇒ nói thiếu file.write và cần thư mục “Đọc và ghi”", () => {
    const text = testReplayCreateErrorMessage(conflict("download_write_capability_missing"), "x");
    expect(text).toContain("file.write");
    expect(text).toContain("Ghi tệp trong thư mục được cấp");
    expect(text).toContain("Đọc và ghi");
    expect(text).not.toContain("download_write_capability_missing");
  });

  it("download_grant_missing và device_unavailable có câu riêng, không phải mã", () => {
    for (const code of ["download_grant_missing", "device_unavailable"]) {
      const text = testReplayCreateErrorMessage(conflict(code), "x");
      expect(text).not.toContain(code);
      expect(text).toContain("Thiết bị");
    }
  });

  it("mã lạ / lỗi khác ⇒ bộ định dạng chung (chữ server, hoặc fallback)", () => {
    expect(testReplayCreateErrorMessage(conflict("Đã có lần chạy thử."), "x")).toBe("Đã có lần chạy thử.");
    expect(testReplayCreateErrorMessage(conflict("toString"), "x")).toBe("toString");
    expect(testReplayCreateErrorMessage(new TypeError("Failed to fetch"), "Mất kết nối.")).toBe("Mất kết nối.");
  });
});
