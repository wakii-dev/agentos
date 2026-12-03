/**
 * Nhãn trạng thái ca làm phải phủ ĐỦ vốn từ của hợp đồng.
 *
 * Vốn từ đọc từ client SINH RA (`contracts/generated/ts/openapi.ts` →
 * `RunStatus`), không chép lại ở đây: một danh sách chép tay trong test là bản
 * sao thứ hai, và nó sẽ lệch cùng lúc với bản đầu. Đó đúng là lỗi file này tồn
 * tại để chặn — backend mở `runs.status` thêm `awaiting_login` (v3-teach-byot
 * O-5: ca làm đỗ chờ chính người nó chạy hộ đăng nhập), Portal không học theo,
 * nên Badge hiện nguyên chuỗi máy `awaiting_login` cho người dùng cuối và ca làm
 * đỗ không nằm trong tab "Đang chờ".
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { prettifyCode, resetUnknownEnumCounts, unknownEnumCounts } from "@/lib/enumLabel";
import {
  fieldLabel,
  inputTypeLabel,
  PARKED_RUN_STATUSES,
  WAITING_RUN_STATUSES,
  isWaitingRunStatus,
  readableRunMessage,
  runProgressNote,
  runStatusLabel,
  workflowStatusLabel,
} from "@/lib/labels";

/** `RunStatus` của hợp đồng, lấy từ client TS sinh ra bởi `make contracts-gen`. */
function contractRunStatuses(): string[] {
  // `process.cwd()` là services/ui-v2 khi chạy `npm test` (khuôn authToken.test.ts).
  const generated = join(process.cwd(), "..", "..", "contracts/generated/ts/openapi.ts");
  const text = readFileSync(generated, "utf8");
  const union = /RunStatus:\s*([\s\S]*?);/.exec(text)?.[1];
  if (!union) throw new Error(`không tìm thấy RunStatus trong ${generated}`);
  const values = [...union.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!);
  // Cổng quét 0 giá trị thì luôn xanh — tệ hơn là không có cổng.
  expect(values.length).toBeGreaterThan(4);
  return values;
}

describe("runStatusLabel ↔ vốn từ hợp đồng", () => {
  it("mọi trạng thái hợp đồng khai đều có nhãn tiếng Việt, không lọt chuỗi máy", () => {
    const missing = contractRunStatuses().filter((status) => {
      const label = runStatusLabel(status);
      // Nhánh fallback trả về chính `status` làm text ⇒ chưa có nhãn.
      return label.text === status;
    });

    expect(missing).toEqual([]);
  });

  it("awaiting_login có nhãn riêng + token màu cảnh báo (đỗ, chưa xong)", () => {
    const label = runStatusLabel("awaiting_login");
    expect(label.text).toBe("Chờ đăng nhập");
    expect(label.cls).toContain("status-warn");
  });

  it("partially_failed (cowork-sheet-row-enrich R-9) ⇒ 'Xong một phần', màu cảnh báo", () => {
    const label = runStatusLabel("partially_failed");
    expect(label.text).toBe("Xong một phần");
    expect(label.cls).toContain("status-warn");
    expect(contractRunStatuses()).toContain("partially_failed");
  });

  it("thiếu trạng thái ⇒ '—', trạng thái lạ ⇒ hiện nguyên văn (không nổ)", () => {
    expect(runStatusLabel(null).text).toBe("—");
    expect(runStatusLabel(undefined).text).toBe("—");
    expect(runStatusLabel("tu_dung_nghi_ra").text).toBe("tu_dung_nghi_ra");
  });
});

describe("tập trạng thái ĐỖ chờ người", () => {
  it("awaiting_login là trạng thái đỗ, nằm trong vốn từ hợp đồng", () => {
    expect(PARKED_RUN_STATUSES).toContain("awaiting_login");
    expect(contractRunStatuses()).toContain("awaiting_login");
  });

  it("tab 'Đang chờ' bao gồm cả chờ duyệt và chờ đăng nhập", () => {
    for (const status of PARKED_RUN_STATUSES) {
      expect(isWaitingRunStatus(status), status).toBe(true);
      expect(WAITING_RUN_STATUSES, status).toContain(status);
    }
    expect(isWaitingRunStatus("pending")).toBe(true);
    // `queued` không phải trạng thái hợp lệ của runs.status (server 422 nếu gửi làm bộ lọc).
    expect(WAITING_RUN_STATUSES).not.toContain("queued");
  });

  it("trạng thái đã kết thúc KHÔNG phải đang chờ", () => {
    for (const status of ["running", "succeeded", "partially_failed", "failed", "cancelled", "degraded"]) {
      expect(isWaitingRunStatus(status), status).toBe(false);
    }
    expect(isWaitingRunStatus(null)).toBe(false);
  });
});

describe("readableRunMessage — bỏ tiền tố máy, giữ nguyên câu", () => {
  const SENTENCE = "Anh/chị finance.lead chưa đăng ký PAT Jira. Vào Kết nối của tôi → Jira để đăng ký.";

  it("bỏ `[<op>:<kind>] ` (operation_errors) và tên lớp ngoại lệ, kể cả khi chồng nhau", () => {
    expect(readableRunMessage(`[?:fetch] ${SENTENCE}`)).toBe(SENTENCE);
    expect(readableRunMessage(`McpCallActivityError: ${SENTENCE}`)).toBe(SENTENCE);
    expect(readableRunMessage(`[s01:fetch] McpCallActivityError: ${SENTENCE}`)).toBe(SENTENCE);
  });

  it("câu không có tiền tố máy giữ nguyên văn; rỗng/null ⇒ chuỗi rỗng", () => {
    expect(readableRunMessage(SENTENCE)).toBe(SENTENCE);
    expect(readableRunMessage("Lỗi: thiếu cột [Mã KH]")).toBe("Lỗi: thiếu cột [Mã KH]");
    expect(readableRunMessage(null)).toBe("");
  });

  it("chỉ có tiền tố ⇒ trả lại nguyên văn (không nuốt thông điệp)", () => {
    expect(readableRunMessage("ValueError:")).toBe("ValueError:");
  });
});

describe("runProgressNote — câu cho tóm tắt rỗng", () => {
  it("đếm bước đã xong từ chính steps của ca làm", () => {
    const note = runProgressNote("Hoàn thành", [
      { status: "succeeded" }, { status: "succeeded" }, { status: "failed" },
    ]);
    expect(note).toContain("Hoàn thành — 2/3 bước đã xong.");
    expect(note).toContain("Nhật ký");
  });

  it("không có bước ⇒ chỉ nói trạng thái", () => {
    expect(runProgressNote("Dừng có lý do", [])).toMatch(/^Dừng có lý do\. /);
  });
});

describe("fieldLabel — nhãn ô nhập, không bao giờ 'undefined'", () => {
  it("label → name → chuỗi rỗng", () => {
    expect(fieldLabel({ name: "otp", label: "Mã OTP" })).toBe("Mã OTP");
    expect(fieldLabel({ name: "otp", label: "  " })).toBe("otp");
    expect(fieldLabel({ name: "otp" })).toBe("otp");
    expect(fieldLabel({ label: 3, name: null })).toBe("");
    expect(fieldLabel({})).toBe("");
  });
});

describe("inputTypeLabel — kiểu input quy trình bằng tiếng Việt", () => {
  it.each([
    ["", "Chữ"], ["text", "Chữ"], ["string", "Chữ"], ["number", "Số"], ["integer", "Số nguyên"],
    ["date", "Ngày"], ["datetime", "Ngày giờ"], ["enum", "Danh sách chọn"], ["boolean", "Có/Không"],
    ["file", "Tệp"], ["file[]", "Nhiều tệp"], ["table", "Bảng dữ liệu"], ["array", "Danh sách"],
    ["object", "Đối tượng"],
  ])("%s → %s", (type, text) => {
    expect(inputTypeLabel(type)).toBe(text);
  });

  it("không phân biệt hoa thường, bỏ khoảng trắng; vắng ⇒ Chữ", () => {
    expect(inputTypeLabel("  DATE ")).toBe("Ngày");
    expect(inputTypeLabel("File[]")).toBe("Nhiều tệp");
    expect(inputTypeLabel(null)).toBe("Chữ");
    expect(inputTypeLabel(undefined)).toBe("Chữ");
  });

  it("kiểu lạ ⇒ Dữ liệu (không in chuỗi máy)", () => {
    expect(inputTypeLabel("uuid")).toBe("Dữ liệu");
  });

  it("có nguồn lựa chọn ⇒ Danh sách chọn bất kể type", () => {
    expect(inputTypeLabel("string", { hasChoices: true })).toBe("Danh sách chọn");
    expect(inputTypeLabel(undefined, { hasChoices: true })).toBe("Danh sách chọn");
    expect(inputTypeLabel("number", { hasChoices: false })).toBe("Số");
  });
});

describe("workflowStatusLabel — mọi trạng thái workflows.status của backend có nhãn (#1688)", () => {
  /** Vốn từ thật: `_status_vocab.py` → `"workflows": { "status": Enum((...)) }` — đọc nguồn, không chép tay. */
  function backendWorkflowStatuses(): string[] {
    const src = readFileSync(join(process.cwd(), "..", "..", "services/runtime/migrations/_status_vocab.py"), "utf8");
    const block = /"workflows":\s*\{\s*(?:#[^\n]*\n\s*)*"status":\s*Enum\(\(([^)]*)\)\)/.exec(src)?.[1];
    if (!block) throw new Error("không tìm thấy workflows.status trong _status_vocab.py");
    const values = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!);
    expect(values.length).toBeGreaterThanOrEqual(5);
    return values;
  }

  // #1698: `workflowStatusLabel` rơi về `prettifyCode` ("probe_state" → "Probe state") cho trạng thái chưa có
  // nhãn, và chữ đó khác mã máy lẫn không khớp /^[a-z_]+$/ — nên kiểm "khác mã / không phải snake_case" để
  // trạng thái mới của BE lọt qua. Ở đây phải là nhãn CÓ TRONG bảng: không bằng mã làm đẹp, và `enumLabel`
  // không được báo "giá trị lạ" cho nó.
  describe("trạng thái chỉ có nhãn fallback ⇒ đỏ (#1698)", () => {
    beforeEach(() => {
      resetUnknownEnumCounts();
      vi.spyOn(console, "warn").mockImplementation(() => {});
    });
    afterEach(() => vi.restoreAllMocks());

    it("mọi trạng thái BE có nhãn trong bảng — không phải mã làm đẹp, enumLabel không báo giá trị lạ", () => {
      const fallbackOnly: string[] = [];
      for (const status of backendWorkflowStatuses()) {
        const text = workflowStatusLabel(status);
        expect(text, status).not.toBe(status);
        expect(text, status).not.toMatch(/^[a-z_]+$/);
        if (text === prettifyCode(status)) fallbackOnly.push(status);
      }
      expect(fallbackOnly, "trạng thái chỉ có nhãn fallback (thêm vào WORKFLOW_STATUS)").toEqual([]);
      expect(unknownEnumCounts()).toEqual({});
      expect(workflowStatusLabel("published")).toBe("Đã phát hành");
    });

    it("bộ kiểm có răng: một trạng thái ngoài bảng bị bắt (chống test vô hại như #1698)", () => {
      const text = workflowStatusLabel("probe_state");
      expect(text).toBe(prettifyCode("probe_state"));
      expect(text).not.toBe("probe_state");
      expect(text).not.toMatch(/^[a-z_]+$/);
      expect(Object.keys(unknownEnumCounts())).toHaveLength(1);
    });
  });

  it("trạng thái lạ ⇒ mã làm đẹp (không thô, không nổ); thiếu ⇒ '—'", () => {
    expect(workflowStatusLabel("brand_new_state")).toBe("Brand new state");
    expect(workflowStatusLabel(null)).toBe("—");
  });
});
