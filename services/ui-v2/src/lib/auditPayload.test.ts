import { describe, expect, it } from "vitest";
import { describePayload, rawErrorClass } from "@/lib/auditPayload";
import { KEY_LABELS } from "@/lib/auditPayloadLabels";

const joined = (v: ReturnType<typeof describePayload>) => v.facts.map((f) => `${f.label}: ${f.value}`).join(" · ");

describe("describePayload (#1690)", () => {
  it("khoá có nhãn → câu đọc được, không còn dạng key=value", () => {
    const v = describePayload({ seen: 1, tool: "search_tickets", server: "ssc", acting_as: "factory.admin.fpt" });
    expect(joined(v)).toBe("Thực hiện bằng tài khoản: factory.admin.fpt · Đã thấy: 1 · Công cụ: search_tickets · Máy chủ: ssc");
    expect(joined(v)).not.toMatch(/\w=\w/);
    expect(v.technical).toHaveLength(0);
  });

  it("bool → Có/Không, null bỏ, trạng thái và loại bước qua nhãn", () => {
    const v = describePayload({ role: "hr.approver", amount: null, escalated: false, status: "ready", step_type: "approval" });
    expect(joined(v)).toBe("Vai trò: Người duyệt Nhân sự · Đã chuyển cấp: Không · Trạng thái: Sẵn sàng · Loại bước: Duyệt");
    expect(joined(v)).not.toContain("null");
  });

  it("id, vân tay, mã băm đi vào phần kỹ thuật, không vào dòng đọc", () => {
    const v = describePayload({ pack_id: "library-report", fingerprint: "cad45cbf3ce3aa", step_id: "s04_approval", status: "failed" });
    expect(joined(v)).toBe("Trạng thái: Lỗi");
    expect(v.technical.map((f) => f.key)).toEqual(["pack_id", "fingerprint", "step_id"]);
    expect(v.technical.find((f) => f.key === "fingerprint")?.raw).toBe("cad45cbf3ce3aa");
  });

  it("lỗi Python thô KHÔNG vào dòng đọc: câu trung tính + tên lớp lỗi ở phần kỹ thuật", () => {
    const raw = "PermissionError: skill 'template_report_fill.fptshop' is owned by someone else";
    const v = describePayload({ detail: raw, status: "failed", pack_id: "library-report" });
    expect(v.sentence).toContain("Không đủ quyền");
    expect(v.sentence).not.toContain("PermissionError");
    expect(joined(v)).not.toContain("PermissionError");
    expect(joined(v)).not.toContain("owned by someone else");
    expect(v.sentenceRaw).toBe(raw);
    expect(v.technical.map((f) => f.raw)).toContain(raw);
    expect(v.technical.map((f) => f.raw)).toContain("PermissionError");
  });

  it("lỗi lạ / Traceback → câu chung, không ném", () => {
    expect(describePayload({ error: "ZeroDivisionError: division by zero" }).sentence).toContain("gặp lỗi khi xử lý");
    expect(describePayload({ detail: "Traceback (most recent call last):\n  File x" }).sentence).toContain("gặp lỗi khi xử lý");
    expect(describePayload({ error: "TimeoutError: x" }).sentence).toContain("Hết thời gian");
  });

  it("`error` là câu tiếng Việt của backend ⇒ giữ nguyên văn, bỏ tiền tố máy", () => {
    const s = "Anh/chị finance.lead chưa đăng ký PAT Jira.";
    expect(describePayload({ error: `[?:fetch] ${s}` }).sentence).toBe(s);
    expect(describePayload({ error: `McpCallActivityError: ${s}` }).sentence).toBe(s);
    expect(rawErrorClass(`McpCallActivityError: ${s}`)).toBeNull();
    expect(rawErrorClass("KeyError: 'x'")).toBe("KeyError");
  });

  it("khoá lạ → mã làm đẹp; object/mảng vào phần kỹ thuật; vượt giới hạn không mất", () => {
    const v = describePayload({ some_new_key: "x", nested: { a: 1 }, a: "1", b: "2", c: "3", d: "4", e: "5" }, 3);
    expect(v.facts[0]).toMatchObject({ label: "Some new key", value: "x" });
    expect(v.facts).toHaveLength(3);
    expect(v.technical.map((f) => f.key)).toEqual(expect.arrayContaining(["nested", "c", "d", "e"]));
    expect(v.technical.find((f) => f.key === "nested")?.raw).toBe('{"a":1}');
  });

  it("bỏ khoá truy vết; payload rỗng/null/không phải object không làm sập", () => {
    expect(describePayload({ request_id: "r", client_ip: "1", trace_id: "t", narrative_status: "none" })).toMatchObject({ sentence: "", facts: [], technical: [] });
    for (const bad of [null, undefined, {}, "x" as never, 5 as never]) {
      expect(describePayload(bad).facts).toEqual([]);
    }
  });
});

describe("describePayload — payload `approval.created` (#1719)", () => {
  // Payload thật do `services/runtime/store.py` (create_approval) ghi.
  const payload = { approval_id: "ap_1", step_id: "s04", role: "hr.approver", required_approvers: 1, escalated: false, amount: null };

  it("không còn nhãn tiếng Anh giữa câu tiếng Việt và vai trò hiện tên người đọc", () => {
    const v = describePayload(payload);
    expect(joined(v)).toBe("Vai trò: Người duyệt Nhân sự · Số người duyệt cần có: 1 · Đã chuyển cấp: Không");
    expect(joined(v)).not.toMatch(/Required|hr\.approver/);
    expect(v.facts.find((f) => f.key === "role")?.raw).toBe("hr.approver"); // mã gốc còn ở tooltip
  });

  it("mọi khoá payload của phiếu duyệt đều có nhãn riêng (không rơi về mã làm đẹp tiếng Anh)", () => {
    for (const key of ["role", "required_approvers", "escalated", "amount"]) {
      expect(Object.keys(KEY_LABELS)).toContain(key);
    }
  });

  it("vai trò lạ → mã làm đẹp, không ném", () => {
    expect(joined(describePayload({ role: "zz.unknown" }))).toBe("Vai trò: Zz unknown");
  });
});

describe("describePayload — `tool.call.succeeded` hai vai (approver-executor-split R-4)", () => {
  // Thứ tự khoá như `services/runtime/activities/mcp_call.py` ghi: approved_by/acting_as nằm sau 4 cặp đầu (maxFacts).
  const payload = {
    server: "jira-admin", tool: "add_user", idempotency_key: "run:s04a", delegation_level: "L3",
    policy_revision: 4, effects: "write", identity_kind: "pat", requester: "ams.operator",
    acting_as: "ams.lead", credential_id: "cred_1", token_strategy: "skill_owner_secret",
    approval_id: "ap_9", approved_by: "ams.approver", zone: "internal",
  };

  it("người duyệt + tài khoản thực hiện luôn ở dòng đọc, approval_id ở phần kỹ thuật", () => {
    const v = describePayload(payload);
    expect(joined(v)).toMatch(/^Người duyệt: ams\.approver · Thực hiện bằng tài khoản: ams\.lead · /);
    expect(v.technical.map((f) => f.key)).toEqual(expect.arrayContaining(["approval_id", "credential_id"]));
  });

  it("phiếu không gác bước (approved_by null) ⇒ không hiện dòng người duyệt", () => {
    const v = describePayload({ ...payload, approval_id: null, approved_by: null });
    expect(joined(v)).not.toContain("Người duyệt");
    expect(joined(v)).toMatch(/^Thực hiện bằng tài khoản: ams\.lead/);
  });
});
