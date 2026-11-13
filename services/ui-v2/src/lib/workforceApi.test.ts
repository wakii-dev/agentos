/**
 * Nhãn + bóc lỗi của `lib/workforceApi.ts`. Thuần, không DOM.
 *
 * Giá trị enum trong test này lấy từ backend (`roster_store.VISIBILITIES/WORKPLACES/
 * STATUSES`, `org_seed._KINDS`) — test đỏ khi FE và backend lệch vocab.
 */
import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import {
  delegationLabel, okRateLabel, proposalActionLabel, proposalErrorCode, proposalStatusChip,
  visibilityLabel, workerStatusChip, workforceErrorMessage, workplaceLabel, orgUnitKindLabel,
} from "@/lib/workforceApi";

describe("nhãn nhân viên số", () => {
  it("phủ đủ vocab của backend", () => {
    expect(["personal", "department", "tenant", "ho"].map(visibilityLabel))
      .toEqual(["Riêng tôi", "Trong bộ phận", "Toàn chuỗi", "Toàn tập đoàn"]);
    expect(["cluster", "workstation", "any"].map(workplaceLabel))
      .toEqual(["Máy chủ nền tảng", "Máy người dùng", "Nơi nào cũng được"]);
    expect(["division", "department", "unit"].map(orgUnitKindLabel))
      .toEqual(["Khối", "Phòng", "Bộ phận"]);
    for (const s of ["active", "disabled", "deprecated", "archived"]) {
      expect(workerStatusChip(s).text).not.toBe(s);
    }
  });

  it("giá trị lạ thì hiện nguyên văn thay vì im lặng bỏ", () => {
    expect(visibilityLabel("galaxy")).toBe("galaxy");
    expect(workerStatusChip("exploded").text).toBe("exploded");
    expect(workerStatusChip(null).text).toBe("—");
  });

  it("nói rõ mức uỷ quyền nào cần người duyệt (L3+)", () => {
    expect(delegationLabel(2)).toContain("tự chạy");
    expect(delegationLabel(3)).toContain("cần người duyệt");
    expect(delegationLabel(null)).toBe("L0 · tự chạy");
  });

  it("phân biệt 'chưa chạy ca nào' với 'chạy mà 0% đạt'", () => {
    expect(okRateLabel(null)).toBe("Chưa có ca");
    expect(okRateLabel(0)).toBe("0% đạt");
    expect(okRateLabel(0.875)).toBe("88% đạt");
  });
});

describe("nhãn đề xuất", () => {
  it("phủ đủ 4 trạng thái của store", () => {
    for (const s of ["pending", "approved", "rejected", "withdrawn"]) {
      expect(proposalStatusChip(s).text).not.toBe(s);
    }
  });

  it("dịch mốc lịch sử, giữ nguyên hành động lạ", () => {
    expect(proposalActionLabel("proposed")).toBe("Gửi đề xuất");
    expect(proposalActionLabel("teleported")).toBe("teleported");
  });
});

describe("thông điệp lỗi", () => {
  const problem = (code: string, detail: string) =>
    new ApiError(409, "Conflict", JSON.stringify({ detail: { code, detail } }));

  it("bóc mã lỗi canonical", () => {
    expect(proposalErrorCode(problem("PROPOSAL_INVALID", "trùng"))).toBe("PROPOSAL_INVALID");
    expect(proposalErrorCode(new Error("mạng lỗi"))).toBeNull();
    expect(proposalErrorCode(new ApiError(500, "Server Error", "<html>"))).toBeNull();
  });

  it("ưu tiên chữ tiếng Việt của backend", () => {
    expect(workforceErrorMessage(problem("PROPOSAL_NOT_PENDING", "Đề xuất không còn chờ duyệt.")))
      .toBe("Đề xuất không còn chờ duyệt.");
  });

  it("403 và 404 có thông điệp riêng, lỗi khác dùng mặc định", () => {
    expect(workforceErrorMessage(new ApiError(403, "Forbidden", ""))).toContain("chưa được cấp quyền");
    expect(workforceErrorMessage(new ApiError(404, "Not Found", ""))).toContain("Không tìm thấy");
    expect(workforceErrorMessage(new Error("boom"), "mặc định")).toBe("mặc định");
  });
});
