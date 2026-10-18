import { describe, expect, it } from "vitest";

import { ApiError } from "./http";
import { teachErrorMessage } from "./teachApi";

/** Thân lỗi canonical RFC 9457 đúng shape `services/api/error_handlers.build_problem_dict`. */
function problem(body: Record<string, unknown>, status = 422): ApiError {
  return new ApiError(status, "Unprocessable Entity", JSON.stringify(body));
}

describe("teachErrorMessage", () => {
  it("nối LÝ DO cụ thể trong errors[] vào detail chung (kích hoạt bị chặn phải nói vì sao)", () => {
    const message = teachErrorMessage(problem({
      code: "WORKFLOW_CONTRACT_INVALID",
      detail: "Quy trình chưa sẵn sàng để kích hoạt.",
      errors: [
        { code: "NEEDS_REFINEMENT", detail: "Có một bước AI mới dựng khung, chưa rõ điều kiện thật." },
        { code: "NEEDS_REFINEMENT", detail: "Có một bước AI mới dựng khung, chưa rõ điều kiện thật." },
      ],
    }));
    expect(message).toBe(
      "Quy trình chưa sẵn sàng để kích hoạt. Có một bước AI mới dựng khung, chưa rõ điều kiện thật.",
    );
  });

  it("không có errors[] ⇒ giữ nguyên detail", () => {
    expect(teachErrorMessage(problem({ code: "X", detail: "Thiếu tên quy trình." }))).toBe("Thiếu tên quy trình.");
  });

  it("thân không phải JSON ⇒ dùng câu mặc định", () => {
    expect(teachErrorMessage(new ApiError(500, "Err", "<html>"), "Mặc định")).toBe("Mặc định");
  });
});
