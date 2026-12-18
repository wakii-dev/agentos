/**
 * work-intake T-14 — client ↔ hợp đồng. `workIntakeTypes.ts` là bản sao tay; test đọc client TS SINH RA
 * (`contracts/generated/ts/openapi.ts`, khuôn `feedbackApi.test.ts`) và so từng enum + tên trường. Danh sách
 * khoá ở đây bị `tsc` ép bằng ĐÚNG mọi khoá của interface (`allKeys`), nên interface ↔ test ↔ hợp đồng là
 * một chuỗi kín. Các test cửa khẳng định đường (`/six-clear`), method, body và tên field multipart.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/http";
import type * as T from "@/lib/workIntakeTypes";

const callMock = vi.fn();
vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: (...args: unknown[]) => callMock(...args) };
});

const { WORK_INTAKE_KEYS, buildAttachmentForm, workIntakeApi, workIntakeErrorCode } = await import("@/lib/workIntakeApi");
const types = await import("@/lib/workIntakeTypes");

const GENERATED = readFileSync(join(process.cwd(), "..", "..", "contracts/generated/ts/openapi.ts"), "utf8");

function schemaBody(name: string): string {
  const body = new RegExp(`\\n {8}${name}: (?:[^\\n]*& )?\\{([\\s\\S]*?)\\n {8}\\};`).exec(GENERATED)?.[1];
  if (!body) throw new Error(`không thấy schema ${name} trong openapi.ts`);
  return body;
}

/** Tên trường cấp 1 (thụt 12 dấu cách). */
function fields(name: string): string[] {
  return [...schemaBody(name).matchAll(/^ {12}(\w+)\??:/gm)].map((m) => m[1]!).sort();
}

/** Giá trị chuỗi của một union enum, giữ thứ tự. */
function enumValues(source: string): string[] {
  return [...source.matchAll(/"([a-z_.]+)"/g)].map((m) => m[1]!);
}

function namedEnum(name: string): string[] {
  const block = new RegExp(`\\n {8}${name}: ([^;]*);`).exec(GENERATED)?.[1];
  if (!block) throw new Error(`không thấy enum ${name}`);
  return enumValues(block);
}

function nestedEnum(schema: string, field: string): string[] {
  const block = new RegExp(`\\b${field}\\??: ([^;]*);`).exec(schemaBody(schema))?.[1];
  if (!block) throw new Error(`không thấy ${schema}.${field}`);
  return enumValues(block);
}

/** Danh sách khoá mà tsc ép phải bằng ĐÚNG tập khoá của `T` (thiếu hay thừa ⇒ lỗi kiểu). */
function allKeys<O>() {
  return <const K extends readonly (keyof O)[]>(keys: K & ([keyof O] extends [K[number]] ? unknown : never)): string[] =>
    [...keys].map(String).sort();
}

beforeEach(() => callMock.mockReset());

describe("vốn từ ↔ hợp đồng sinh ra", () => {
  it.each([
    ["WorkIntakeStatus", types.WORK_INTAKE_STATUSES],
    ["WorkIntakeWorkplaceMode", types.WORK_INTAKE_WORKPLACE_MODES],
    ["WorkIntakeLane", types.WORK_INTAKE_LANES],
    ["WorkIntakeAttachmentRole", types.WORK_INTAKE_ATTACHMENT_ROLES],
    ["WorkIntakeDuplicateLevel", types.WORK_INTAKE_DUPLICATE_LEVELS],
    ["WorkIntakeDuplicateStatus", types.WORK_INTAKE_DUPLICATE_STATUSES],
    ["WorkIntakeDuplicateChoice", types.WORK_INTAKE_DUPLICATE_CHOICES],
    ["WorkIntakeSixClearState", types.WORK_INTAKE_SIX_CLEAR_STATES],
    ["WorkIntakeFlowGroup", types.WORK_INTAKE_FLOW_GROUPS],
    ["WorkIntakeChecklistKey", types.WORK_INTAKE_CHECKLIST_KEYS],
  ])("%s khớp đúng thứ tự", (name, values) => {
    expect([...values]).toEqual(namedEnum(name));
  });

  it("15 khoá 6 RÕ đúng thứ tự form (một nguồn: work-intake-six-clear.schema.json)", () => {
    expect(types.WORK_INTAKE_SIX_CLEAR_FIELD_IDS).toHaveLength(15);
    expect([...types.WORK_INTAKE_SIX_CLEAR_FIELD_IDS]).toEqual(namedEnum("WorkIntakeSixClearFieldId"));
    const schema = JSON.parse(readFileSync(
      join(process.cwd(), "..", "..", "contracts/schemas/work-intake-six-clear.schema.json"), "utf8",
    )) as { $defs: { WorkIntakeSixClearFieldId: { enum: string[] } } };
    expect([...types.WORK_INTAKE_SIX_CLEAR_FIELD_IDS]).toEqual(schema.$defs.WorkIntakeSixClearFieldId.enum);
  });

  it("enum lồng: from/kind của câu hỏi, actor/kind của sự kiện, lý do LLM, bộ lọc dup, định dạng xuất", () => {
    expect([...types.WORK_INTAKE_QUESTION_FROMS]).toEqual(nestedEnum("AskBackQuestion", "from"));
    expect([...types.WORK_INTAKE_QUESTION_KINDS]).toEqual(nestedEnum("AskBackQuestion", "kind"));
    expect([...types.WORK_INTAKE_ACTOR_KINDS]).toEqual(nestedEnum("WorkIntakeEvent", "actor_kind"));
    expect([...types.WORK_INTAKE_EVENT_KINDS]).toEqual(nestedEnum("WorkIntakeEvent", "kind"));
    expect([...types.WORK_INTAKE_LLM_REASONS]).toEqual(nestedEnum("WorkIntakeAskBack", "llm_reason"));
    const dup = /\n {4}list_work_intakes_manage: \{[\s\S]*?\bdup\?: ([^;]*);/.exec(GENERATED)?.[1] ?? "";
    expect([...types.WORK_INTAKE_DUP_FILTERS]).toEqual(enumValues(dup));
    const fmt = /\n {4}export_work_intakes: \{[\s\S]*?\bformat\?: ([^;]*);/.exec(GENERATED)?.[1] ?? "";
    expect([...types.WORK_INTAKE_EXPORT_FORMATS]).toEqual(enumValues(fmt));
  });

  it.each([
    ["WorkIntake", allKeys<T.WorkIntake>()(["assignee_sub", "code", "created_at", "duplicate_of", "intake_id", "lane", "pic_sub", "revision", "status", "submitted_at", "submitter_sub", "teach_session_id", "teacher_sub", "tenant_id", "title", "updated_at", "workflow_id", "workplace_chain", "workplace_chain_name", "workplace_mode"])],
    ["WorkIntakeSummary", allKeys<T.WorkIntakeSummary>()(["assignee_sub", "code", "created_at", "duplicate_level", "duplicate_status", "hours_per_month", "intake_id", "lane", "status", "submitted_at", "submitter_sub", "tenant_id", "tenant_name", "title", "updated_at", "workplace_chain", "workplace_chain_name", "workplace_mode"])],
    ["WorkIntakeDetail", allKeys<T.WorkIntakeDetail>()(["askback", "attachments", "checklist", "duplicate_ack", "duplicate_check", "events", "expired_attachments", "hours_per_month", "intake", "six_ro", "story"])],
    ["WorkIntakeAskBack", allKeys<T.WorkIntakeAskBack>()(["answers", "llm_outcome", "llm_reason", "missing_file_notes", "questions", "questions_stale"])],
    ["WorkIntakeAskResult", allKeys<T.WorkIntakeAskResult>()(["askback", "duplicate_check", "intake"])],
    ["AskBackQuestion", allKeys<T.AskBackQuestion>()(["allow_other", "evidence", "field", "file_ref", "from", "group", "kind", "node_label", "options", "origin", "question_id", "text"])],
    ["WorkIntakeAnswer", allKeys<T.WorkIntakeAnswer>()(["choice", "other_text", "question_id"])],
    ["SixRoField", allKeys<T.SixRoField>()(["field_id", "required", "stale", "state", "value"])],
    ["WorkIntakeSixClear", allKeys<T.WorkIntakeSixClear>()(["fields"])],
    ["WorkIntakeSixRoFieldSpec", allKeys<T.WorkIntakeSixRoFieldSpec>()(["field_id", "group", "required_modes"])],
    ["WorkIntakeChecklistItem", allKeys<T.WorkIntakeChecklistItem>()(["done", "key", "required"])],
    ["WorkIntakeAttachment", allKeys<T.WorkIntakeAttachment>()(["attachment_id", "content_type", "created_at", "event_id", "file_name", "intake_id", "role", "sha256", "size_bytes", "source_link", "step_key"])],
    ["WorkIntakeAttachmentForm", allKeys<T.WorkIntakeAttachmentInput>()(["files", "role", "source_link", "step_key"])],
    ["WorkIntakeEvent", allKeys<T.WorkIntakeEvent>()(["actor_kind", "body", "created_at", "event_id", "from_status", "intake_id", "kind", "payload", "to_status"])],
    ["DuplicateCandidate", allKeys<T.DuplicateCandidate>()(["kind", "lexical", "name", "output_match", "owner", "ref", "same_submitter", "similarity", "status", "systems_overlap", "tenant_id", "tenant_name"])],
    ["DuplicateCheck", allKeys<T.DuplicateCheck>()(["candidates", "check_id", "checked_at", "input_hash", "level", "note", "status"])],
    ["WorkIntakeDuplicateAck", allKeys<T.WorkIntakeDuplicateAck>()(["at", "check_id", "choice", "note", "target_ref"])],
    ["WorkIntakeDuplicateAckPost", allKeys<T.WorkIntakeDuplicateAckPost>()(["check_id", "choice", "note", "target_ref"])],
    ["WorkIntakePatch", allKeys<T.WorkIntakePatch>()(["assignee_sub", "duplicate_of", "lane", "pic_sub", "reply", "status", "teacher_sub", "workflow_id"])],
    ["WorkIntakeSettings", allKeys<T.WorkIntakeSettings>()(["allowed_types", "approve_lanes", "duplicate", "enabled", "lanes", "limits", "retention_days", "six_ro_fields", "teach_bridge_enabled", "transitions", "where_vocab", "workplace_modes", "workplace_options"])],
    ["WorkIntakeExamples", allKeys<T.WorkIntakeExamples>()(["items", "mode", "version"])],
    ["WorkIntakeCreate", allKeys<T.WorkIntakeCreate>()(["title", "workplace_chain", "workplace_mode"])],
    ["TeachBrief", allKeys<T.TeachBrief>()(["description", "name", "samples"])],
  ])("trường của %s khớp hợp đồng", (name, expected) => {
    expect(fields(name)).toEqual(expected);
  });

  it("limits có đủ 4 trần; WorkIntakePage.items là WorkIntakeSummary; TeachBrief.samples đủ 4 trường", () => {
    const limits = /limits: \{([\s\S]*?)\n {12}\};/.exec(schemaBody("WorkIntakeSettings"))?.[1] ?? "";
    expect([...limits.matchAll(/^ {16}(\w+):/gm)].map((m) => m[1]).sort())
      .toEqual(allKeys<T.WorkIntakeSettings["limits"]>()(["max_file_bytes", "max_files", "max_files_per_step", "max_ticket_bytes"]));
    expect(GENERATED).toMatch(/\n {8}WorkIntakePage: [^\n]*"next_cursor" \| "has_more"[^\n]*\n {12}items: components\["schemas"\]\["WorkIntakeSummary"\]\[\];/);
    const samples = /samples: \{([\s\S]*?)\}\[\];/.exec(schemaBody("TeachBrief"))?.[1] ?? "";
    expect([...samples.matchAll(/^ {16}(\w+):/gm)].map((m) => m[1]).sort())
      .toEqual(allKeys<T.TeachBrief["samples"][number]>()(["attachment_id", "file_name", "input_name", "step_key"]));
  });

  it("body PUT: story (+ title, workplace_mode — D4); answers; overrides của six-clear; six-clear trả revision (D5)", () => {
    expect(fields("WorkIntakeStoryPut")).toEqual(
      [...allKeys<T.WorkIntakeStoryPut>()(["story", "title", "workplace_chain", "workplace_mode"]), "expected_revision"].sort(),
    );
    expect(fields("WorkIntakeSixClearResult")).toEqual(allKeys<T.WorkIntakeSixClearResult>()(["revision", "six_ro"]));
    expect(fields("WorkIntakeReplyResult")).toEqual(allKeys<T.WorkIntakeReplyResult>()(["event", "revision"]));
    expect(GENERATED).toMatch(/\n {8}WorkIntakeAskBack: \{[\s\S]*?missing_file_notes: components\["schemas"\]\["WorkIntakeMissingFileNotes"\];/);
    expect(schemaBody("WorkIntakeMissingFileNotes")).toMatch(/\[key: string\]: string;/);
    expect(fields("WorkIntakeAnswersPut")).toEqual(["answers", "expected_revision", "missing_file_notes"]);
    expect(fields("WorkIntakeSixClearPut")).toEqual(["expected_revision", "overrides"]);
    expect(fields("WorkIntakeRevision")).toEqual(["expected_revision"]);
    expect(fields("WorkIntakeTeachLinkPost")).toEqual(["session_id"]);
    expect(fields("WorkIntakeWithdrawPost")).toEqual(["reason"]);
    expect(fields("WorkIntakeReplyPost")).toEqual(["body"]);
  });
});

/** Tham số query cấp 1 của một operation (thụt 16). */
function queryParams(operation: string): string[] {
  const body = new RegExp(`\\n {4}${operation}: \\{[\\s\\S]*?query\\??: \\{([\\s\\S]*?)\\n {12}\\};`).exec(GENERATED)?.[1];
  if (!body) throw new Error(`không thấy query của ${operation}`);
  return [...body.matchAll(/^ {16}(\w+)\??:/gm)].map((m) => m[1]!).sort();
}

/** Đường + method của một operation trong `paths` (để client và hợp đồng không lệch đường). */
function pathOf(operation: string): { path: string; method: string } {
  const re = new RegExp(`\\n {4}"([^"]+)": \\{(?:(?!\\n {4}"/)[\\s\\S])*?\\n {8}(get|put|post|delete|patch): operations\\["${operation}"\\]`);
  const m = re.exec(GENERATED);
  if (!m) throw new Error(`không thấy đường của ${operation}`);
  return { path: m[1]!, method: m[2]!.toUpperCase() };
}

describe("query + đường ↔ hợp đồng sinh ra", () => {
  it("bộ lọc màn quản lý / xuất / của tôi / ví dụ", () => {
    const manageFilters = allKeys<T.WorkIntakeManageFilters>()(["assignee", "dup", "lane", "q", "status", "tenant_id", "workplace_chain", "workplace_mode"]);
    expect(queryParams("list_work_intakes_manage")).toEqual([...manageFilters, "cursor", "limit"].sort());
    expect(queryParams("export_work_intakes")).toEqual([...manageFilters, "format"].sort());
    expect(queryParams("list_my_work_intakes")).toEqual(["cursor", "limit", "status"]);
    expect(queryParams("list_work_intake_examples")).toEqual(["mode"]);
  });

  it.each([
    ["put_work_intake_six_clear", "/work-intake/{intake_id}/six-clear", "PUT"],
    ["put_work_intake_story", "/work-intake/{intake_id}/story", "PUT"],
    ["put_work_intake_answers", "/work-intake/{intake_id}/answers", "PUT"],
    ["ask_work_intake", "/work-intake/{intake_id}/ask", "POST"],
    ["submit_work_intake", "/work-intake/{intake_id}/submit", "POST"],
    ["check_work_intake_duplicates", "/work-intake/{intake_id}/duplicate-check", "POST"],
    ["ack_work_intake_duplicates", "/work-intake/{intake_id}/duplicate-ack", "POST"],
    ["update_work_intake", "/work-intake/{intake_id}", "PATCH"],
    ["delete_work_intake_attachment", "/work-intake/{intake_id}/attachments/{attachment_id}", "DELETE"],
  ])("%s = %s %s", (operation, path, method) => {
    expect(pathOf(operation)).toEqual({ path, method });
  });
});

describe("form multipart", () => {
  it("files lặp lại + role + step_key + source_link", () => {
    const a = new File(["a"], "BaoCaoQuy_mau.csv", { type: "text/csv" });
    const b = new File(["b"], "anh.png", { type: "image/png" });
    const form = buildAttachmentForm({ files: [a, b], role: "input", step_key: "s1", source_link: "https://x.test/r" });
    expect(form.getAll("files").map((f) => (f as File).name)).toEqual(["BaoCaoQuy_mau.csv", "anh.png"]);
    expect(form.get("role")).toBe("input");
    expect(form.get("step_key")).toBe("s1");
    expect(form.get("source_link")).toBe("https://x.test/r");
  });

  it("không có step_key/source_link ⇒ không gửi field đó (cả phiếu)", () => {
    const form = buildAttachmentForm({ files: [], role: "other" });
    expect([...form.keys()]).toEqual(["role"]);
  });
});

describe("đường gọi", () => {
  it("đọc: settings, examples, get, mine, manage, teach-brief; id được encode", async () => {
    callMock.mockResolvedValue({});
    await workIntakeApi.settings();
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/settings");
    await workIntakeApi.examples("fptshop");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/examples?mode=fptshop");
    await workIntakeApi.get("wi/1");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi%2F1");
    await workIntakeApi.listMine({ status: "draft", cursor: "c1", limit: 20 });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/mine?status=draft&cursor=c1&limit=20");
    await workIntakeApi.listMine();
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/mine");
    await workIntakeApi.listManage({ status: "submitted", dup: "unavailable", q: "", cursor: "c2" });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/manage?status=submitted&dup=unavailable&cursor=c2");
    await workIntakeApi.teachBrief("wi_1");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/teach-brief");
  });

  it("ghi: body JSON đúng hợp đồng, luôn kèm expected_revision", async () => {
    callMock.mockResolvedValue({});
    await workIntakeApi.createDraft({ title: "Đối soát", workplace_mode: "office" });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake", { method: "POST", body: { title: "Đối soát", workplace_mode: "office" } });
    await workIntakeApi.putStory("wi_1", { story: { pain: "x" } }, 3);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/story", { method: "PUT", body: { story: { pain: "x" }, expected_revision: 3 } });
    await workIntakeApi.putStory("wi_1", { story: {}, title: "Đối soát", workplace_mode: "fptshop" }, 4);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/story", { method: "PUT", body: { story: {}, title: "Đối soát", workplace_mode: "fptshop", expected_revision: 4 } });
    await workIntakeApi.ask("wi_1", 4);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/ask", { method: "POST", body: { expected_revision: 4 } });
    const answers = { answers: [{ question_id: "bank.review", choice: "Gửi thẳng" }], missing_file_notes: { s3: "file Bravo" }, expected_revision: 5 };
    await workIntakeApi.putAnswers("wi_1", answers);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/answers", { method: "PUT", body: answers });
    await workIntakeApi.putSixRo("wi_1", { "problem.kpi": "Giảm 20 giờ", budget: null }, 6);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/six-clear", { method: "PUT", body: { overrides: { "problem.kpi": "Giảm 20 giờ", budget: null }, expected_revision: 6 } });
    await workIntakeApi.duplicateCheck("wi_1");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/duplicate-check", { method: "POST", body: {} });
    await workIntakeApi.duplicateAck("wi_1", { check_id: "c", choice: "proceed_different", note: "khác" });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/duplicate-ack", { method: "POST", body: { check_id: "c", choice: "proceed_different", note: "khác" } });
    await workIntakeApi.submit("wi_1", 7);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/submit", { method: "POST", body: { expected_revision: 7 } });
    await workIntakeApi.withdraw("wi_1");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/withdraw", { method: "POST", body: {} });
    await workIntakeApi.withdraw("wi_1", "trùng");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/withdraw", { method: "POST", body: { reason: "trùng" } });
    await workIntakeApi.reply("wi_1", "đã bổ sung");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/replies", { method: "POST", body: { body: "đã bổ sung" } });
    await workIntakeApi.patch("wi_1", { status: "approved", lane: "teach" });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1", { method: "PATCH", body: { status: "approved", lane: "teach" } });
    await workIntakeApi.teachLink("wi_1", "ts_9");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/teach-link", { method: "POST", body: { session_id: "ts_9" } });
    const form = new FormData();
    await workIntakeApi.uploadFiles("wi_1", form);
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/attachments", { method: "POST", body: form });
    await workIntakeApi.removeFile("wi_1", "wia/2");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/attachments/wia%2F2", { method: "DELETE" });
  });

  it("exportFile: mặc định xlsx + bộ lọc; json được gói thành Blob; tên work-intake-YYYYMMDD.<fmt>", async () => {
    const blob = new Blob(["x"]);
    callMock.mockResolvedValueOnce(blob);
    const file = await workIntakeApi.exportFile({ status: "submitted", lane: "teach", tenant_id: "t1" });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/export?format=xlsx&status=submitted&lane=teach&tenant_id=t1");
    expect(file.blob).toBe(blob);
    expect(file.filename).toMatch(/^work-intake-\d{8}\.xlsx$/);
    callMock.mockResolvedValueOnce([{ intake: { intake_id: "wi_1" } }]);
    const json = await workIntakeApi.exportFile({ format: "json" });
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/export?format=json");
    expect(json.filename).toMatch(/^work-intake-\d{8}\.json$/);
    expect(JSON.parse(await json.blob.text())).toEqual([{ intake: { intake_id: "wi_1" } }]);
  });

  it("attachmentFile: cùng đường tải tệp, trả File mang tên gốc", async () => {
    callMock.mockResolvedValueOnce(new Blob(["a,b"], { type: "text/csv" }));
    const file = await workIntakeApi.attachmentFile("wi_1", "wia/1", "BaoCaoQuy_mau.csv");
    expect(callMock).toHaveBeenLastCalledWith("/work-intake/wi_1/attachments/wia%2F1");
    expect([file.name, file.type, await file.text()]).toEqual(["BaoCaoQuy_mau.csv", "text/csv", "a,b"]);
  });

  it("attachmentFile: server trả JSON đã parse ⇒ ném lỗi, KHÔNG chép lại bằng JSON.stringify (byte đổi, F-13)", async () => {
    const { WorkIntakeSampleBytesError } = await import("@/lib/workIntakeApi");
    callMock.mockResolvedValueOnce({ a: 1 });
    await expect(workIntakeApi.attachmentFile("wi_1", "wia_1", "mau.json")).rejects.toBeInstanceOf(WorkIntakeSampleBytesError);
  });

  it("attachmentUrl đi qua BFF, không gọi call()", () => {
    expect(workIntakeApi.attachmentUrl("wi_1", "wia_2")).toBe("/bff/api/work-intake/wi_1/attachments/wia_2");
    expect(callMock).not.toHaveBeenCalled();
  });
});

describe("WORK_INTAKE_KEYS + mã lỗi", () => {
  it("mọi khoá bắt đầu bằng gốc chung; bộ lọc nằm trong khoá", () => {
    const keys = [
      WORK_INTAKE_KEYS.settings, WORK_INTAKE_KEYS.examples("office"), WORK_INTAKE_KEYS.mine({}),
      WORK_INTAKE_KEYS.manage({ status: "submitted" }), WORK_INTAKE_KEYS.detail("wi_1"), WORK_INTAKE_KEYS.teachBrief("wi_1"),
    ];
    for (const key of keys) expect(key[0]).toBe(WORK_INTAKE_KEYS.all[0]);
    expect(WORK_INTAKE_KEYS.manage({ status: "submitted" })).not.toEqual(WORK_INTAKE_KEYS.manage({ status: "approved" }));
    expect(new Set(keys.map((k) => k[1])).size).toBe(keys.length);
  });

  it("workIntakeErrorCode đọc detail.error; lỗi khác ⇒ null", () => {
    const body = JSON.stringify({ detail: { error: "WORK_INTAKE_STALE_REVISION", detail: "đã đổi" } });
    expect(workIntakeErrorCode(new ApiError(409, "Conflict", body))).toBe("WORK_INTAKE_STALE_REVISION");
    expect(workIntakeErrorCode(new ApiError(500, "x", "not json"))).toBeNull();
  });
});
