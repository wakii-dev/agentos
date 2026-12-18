/**
 * The words "Máy này" puts on a waiting shift (#2657): the reason the HOST sends,
 * the button that fixes that reason, and a connection error as a sentence.
 */
import { describe, expect, it } from "vitest";

// The host's reason strings, read as text (no Node API in webview code).
import enforcer from "../src-tauri/src/enforcer.rs?raw";
import hostJobs from "../src-tauri/src/jobs.rs?raw";

/** `RESOLVABLE_DEGRADE_REASONS` of services/runtime/devices/jobs.py — the only ones
 *  the retry route re-queues (Vite will not read outside this app, so it is copied). */
const RESOLVABLE = ["login_required", "device_revoked", "grant_miss", "approval_timeout"];

import { describeLastError, describeWaiting, waitingAction } from "./machine";

describe("describeWaiting", () => {
  it("names a missing folder grant with the host's own spelling (grant_miss)", () => {
    // RED when the copy is keyed by a paraphrase ("grant_missing"): the row fell
    // back to "Đang chờ máy này" and the person was never told a folder was missing.
    expect(describeWaiting({ job_id: "ej_1", degrade_reason: "grant_miss" })).toBe("Cần cấp quyền thư mục cho máy");
  });

  it("keys every resumable reason exactly as the host and server spell it", () => {
    // The host spells them so (RED when a constant is renamed on one side only).
    expect(enforcer).toContain('pub const GRANT_MISS: &str = "grant_miss";');
    expect(hostJobs).toContain('pub const LOGIN_REQUIRED: &str = "login_required";');
    expect(hostJobs).toContain('pub const APPROVAL_TIMEOUT: &str = "approval_timeout";');
    for (const reason of RESOLVABLE) {
      expect(describeWaiting({ job_id: "ej", degrade_reason: reason }), reason).not.toBe("Ca làm đang chờ máy này");
      expect(waitingAction({ job_id: "ej", degrade_reason: reason }).resume, reason).toBeTruthy();
    }
  });

  it("says the step by its name, the machine and since when, and never shows an id (#3326)", () => {
    const at = new Date(2026, 11, 17, 14, 28);
    expect(describeWaiting({
      job_id: "ej", degrade_reason: "folder_needed", step_id: "s01_folder", step_name: "Đọc tên file",
      device_name: "LAPTOP-01", created_at: at.toISOString(),
    })).toBe("Cần anh chị chọn thư mục trên máy LAPTOP-01 · Đọc tên file · từ 14:28");
    expect(describeWaiting({ job_id: "ej", degrade_reason: "login_required", step_id: "s03__device" }))
      .toBe("Cần anh chị đăng nhập rồi chạy tiếp");
    // Any machine may take it: each one names itself. A name with "Máy" is not said twice.
    expect(describeWaiting({ job_id: "ej", degrade_reason: "folder_needed" }, "Máy macos"))
      .toBe("Cần anh chị chọn thư mục trên máy macos");
  });

  it("never prints an unknown reason code", () => {
    const text = describeWaiting({ job_id: "ej", degrade_reason: "some_new_code" });
    expect(text).toBe("Ca làm đang chờ máy này");
    expect(text).not.toContain("some_new_code");
  });
});

describe("waitingAction", () => {
  it("offers the sign-in button only for a sign-in wait", () => {
    expect(waitingAction({ job_id: "ej", degrade_reason: "login_required" })).toEqual({ resume: "Tôi đã đăng nhập" });
    expect(waitingAction({ job_id: "ej", degrade_reason: "grant_miss" }).resume).not.toBe("Tôi đã đăng nhập");
  });

  it("sends a missing folder grant to the Portal's Thiết bị page, then resumes", () => {
    const action = waitingAction({ job_id: "ej", degrade_reason: "grant_miss" });
    expect(action.portal).toEqual({ path: "/devices", label: "Mở trang Thiết bị" });
    expect(action.resume).toBe("Đã cấp quyền, chạy tiếp");
    expect(action.hint).toContain("Thiết bị");
  });

  it.each(["extension_missing", "allowlist_miss", "write_confirm_timeout", "account_mismatch", "unknown", null])(
    "offers no retry for %s — the server refuses to re-queue it",
    (reason) => {
      const action = waitingAction({ job_id: "ej", degrade_reason: reason });
      expect(action.resume).toBeUndefined();
      expect(action.hint).toBeTruthy();
    },
  );
});

describe("describeLastError", () => {
  it.each([
    ["transport:connect", "Không kết nối được tới máy chủ"],
    ["edge_connect", "Không kết nối được tới máy chủ"],
    ["policy_invalid:rollback", "Chính sách của máy không hợp lệ"],
    ["native_host_permission", "Cần cài lại phần nối với trình duyệt"],
    ["something_else", "Kết nối với máy chủ bị gián đoạn"],
  ])("puts %s into words and keeps the code for support", (code, words) => {
    const text = describeLastError(code);
    expect(text.startsWith(words)).toBe(true);
    expect(text).toContain(`(mã: ${code})`);
  });
});
