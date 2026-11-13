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

  // TD-0251: FastAPI 422 (`error_handlers.request_validation_handler`) trả `detail` là MẢNG
  // `{loc, msg, type}` — phải liệt kê trường sai, không rơi về câu chung chung.
  it("detail dạng mảng validate ⇒ liệt kê `trường: lý do`, bỏ trùng", () => {
    const message = teachErrorMessage(problem({
      detail: [
        { loc: ["body", "title"], msg: "Field required", type: "missing" },
        { loc: ["body", "owner_worker_id"], msg: "Input should be a valid string", type: "string_type" },
        { loc: ["body", "title"], msg: "Field required", type: "missing" },
      ],
    }), "Mặc định");
    expect(message).toBe("title: Field required; owner_worker_id: Input should be a valid string");
  });

  it("detail mảng không có msg ⇒ dùng câu mặc định", () => {
    expect(teachErrorMessage(problem({ detail: [{ loc: ["body"] }] }), "Mặc định")).toBe("Mặc định");
  });
});
