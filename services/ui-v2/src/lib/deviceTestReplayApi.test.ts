/**
 * TD-1157 — câu cho mã lỗi trình duyệt của lần chạy thử (`failureCodeLabel`). Đỏ khi một mã
 * tiện ích thật sự phát ra mất câu tiếng Việt, hoặc mã lạ bị nuốt thay vì hiện kèm mã.
 */
import { describe, expect, it } from "vitest";
import { failureCodeLabel } from "@/lib/deviceTestReplayApi";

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
  });

  it("mã lạ ⇒ câu chung kèm mã; vắng ⇒ không có câu", () => {
    expect(failureCodeLabel("step_3_selectors")).toBe("Lỗi trên máy khi chạy thử (mã: step_3_selectors).");
    expect(failureCodeLabel(null)).toBeNull();
    expect(failureCodeLabel("")).toBeNull();
  });
});
