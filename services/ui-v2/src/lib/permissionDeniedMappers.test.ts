/**
 * Spec v3-identity-access-layer R-5 / D-6 (T-5b): 403 của CỔNG QUYỀN core (problem
 * `PERMISSION_DENIED` + `permission`, `services/api/errors.py::permission_denied`) đi
 * qua MỘT câu `NO_PERMISSION_MESSAGE` ở bộ định dạng chung và mọi mapper theo module;
 * 403 khác (CSRF, refusal nghiệp vụ, legacy) giữ câu riêng của mapper đó.
 */
import { describe, expect, it } from "vitest";
import { ApiError, NO_PERMISSION_MESSAGE } from "@/lib/http";
import { formatApiError } from "@/lib/teachErrors";
import { guardErrorMessage } from "@/lib/guardApi";
import { recordingErrorMessage } from "@/lib/recordingApi";
import { approvalErrorMessage, taskErrorMessage } from "@/lib/approvalsApi";

const gate = (permission: string) => new ApiError(403, "Forbidden", JSON.stringify({
  type: "/problems/permission-denied", status: 403, code: "PERMISSION_DENIED", category: "permission",
  detail: `Tài khoản chưa có quyền '${permission}' để dùng chức năng này.`, permission,
}));
const csrf = new ApiError(403, "Forbidden", JSON.stringify({ error: "forbidden", reason: "csrf_mismatch" }));

const MAPPERS: [string, (e: unknown) => string, string, string][] = [
  ["formatApiError", (e) => formatApiError(e), "workers.read",
    "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng."],
  ["guardErrorMessage", guardErrorMessage, "guard.admin",
    "Bạn chưa được cấp quyền quản trị an toàn nội dung (guard.admin)."],
  ["recordingErrorMessage", (e) => recordingErrorMessage(e), "recording.manage",
    "Bạn chưa được cấp quyền quản lý bản ghi (recording.manage)."],
  ["approvalErrorMessage", approvalErrorMessage, "approvals.decide",
    "Bạn không có quyền quyết định phiếu này (cần quyền approvals.decide)."],
  ["taskErrorMessage", taskErrorMessage, "tasks.manage",
    "Bạn không có quyền xử lý việc này (cần quyền tasks.manage)."],
];

describe.each(MAPPERS)("%s", (_name, mapper, permission, ownCopy) => {
  it("cổng quyền ⇒ NO_PERMISSION_MESSAGE (không hiện `detail` của cổng)", () => {
    expect(mapper(gate(permission))).toBe(NO_PERMISSION_MESSAGE);
  });

  it("403 khác (CSRF của BFF) ⇒ giữ câu riêng của mapper", () => {
    expect(mapper(csrf)).toBe(ownCopy);
  });
});
