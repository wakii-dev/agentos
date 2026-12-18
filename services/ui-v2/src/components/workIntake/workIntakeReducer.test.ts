/**
 * work-intake T-15 — reducer là writer duy nhất của bản nháp (R-19, INV-1). Mỗi luật hợp nhất ở đầu
 * `workIntakeReducer.ts` có một khối test đỏ khi gỡ luật đó: câu hỏi cũ (stale), đếm sửa/lưu, HYDRATE sau 409
 * giữ phần chưa lưu, phiếu 6 RÕ của server + ô sửa tay (D8), phương án mở của câu "Khác" (D9), đổi chế độ gửi
 * cùng lời kể (D4), ghi chú tệp theo bước (D6), và các thao tác bước/thao tác theo prototype.
 */
import { describe, expect, it } from "vitest";
import {
  FIRST_STEP_KEY, displayedSixRo, hasFormData, initialWorkIntakeState, isDirty, normalizeStory, storyToWire, workIntakeReducer,
  type WorkIntakeAction, type WorkIntakeDraftState,
} from "@/components/workIntake/workIntakeReducer";
import type {
  AskBackQuestion, SixRoField, WorkIntake, WorkIntakeDetail, WorkIntakeSixClearFieldId,
} from "@/lib/workIntakeTypes";
import { WORK_INTAKE_SIX_CLEAR_FIELD_IDS } from "@/lib/workIntakeTypes";

const run = (state: WorkIntakeDraftState, ...actions: WorkIntakeAction[]) => actions.reduce(workIntakeReducer, state);

const intake = (over: Partial<WorkIntake> = {}): WorkIntake => ({
  intake_id: "wi_1", code: null, tenant_id: "t1", submitter_sub: "u1", workplace_mode: "office", workplace_chain: "t1", workplace_chain_name: null, title: "Việc trên server",
  status: "asking", lane: null, assignee_sub: null, teacher_sub: null, pic_sub: null, duplicate_of: null,
  teach_session_id: null, workflow_id: null, revision: 5, submitted_at: null, created_at: "2026-12-15T00:00:00Z",
  updated_at: "2026-12-15T00:00:00Z", ...over,
});

const question = (id: string): AskBackQuestion => ({
  question_id: id, origin: "bank", field: "output.steps", from: "story", text: "Câu hỏi mẫu?", options: ["A", "B"],
  allow_other: true, group: "do", node_label: "Nhãn", kind: "choice",
});

const sixRo = (over: Partial<Record<WorkIntakeSixClearFieldId, Partial<SixRoField>>> = {}): { fields: SixRoField[] } => ({
  fields: WORK_INTAKE_SIX_CLEAR_FIELD_IDS.map((field_id) => ({
    field_id, value: "", state: "missing", required: true, stale: false, ...over[field_id],
  })),
});

const detail = (over: Partial<WorkIntakeDetail> = {}): WorkIntakeDetail => ({
  intake: intake(),
  story: { pain: "server pain", steps: [{ key: "k1", where: "email", system_name: null, access_link: "", actions: ["gửi"], have_after: "" }] },
  askback: { questions: [question("bank.review"), question("q")], answers: [{ question_id: "bank.review", choice: "A" }], missing_file_notes: { k1: "file Bravo" }, questions_stale: false, llm_outcome: null, llm_reason: null },
  six_ro: sixRo({ "problem.kpi": { value: "KPI server", state: "override", stale: true } }),
  checklist: [], hours_per_month: null, duplicate_check: null, duplicate_ack: null, events: [], attachments: [], expired_attachments: 0,
  ...over,
});

const hydrated = () => run(initialWorkIntakeState(), { type: "HYDRATE", detail: detail() });

describe("luật 1 — sửa lời kể khi đã có câu hỏi ⇒ questionsStale", () => {
  it("chưa có câu hỏi ⇒ không stale; có câu hỏi ⇒ mọi kiểu sửa lời kể đều stale", () => {
    expect(run(initialWorkIntakeState(), { type: "SET_TITLE", title: "x" }).questionsStale).toBe(false);
    const edits: WorkIntakeAction[] = [
      { type: "SET_TITLE", title: "x" }, { type: "PATCH_STORY", patch: { recipient: "x" } }, { type: "ADD_STEP", key: "k2" },
      { type: "PATCH_STEP", key: "k1", patch: { system_name: "x" } }, { type: "SET_ACTION", key: "k1", index: 0, text: "x" },
      { type: "INSERT_ACTION", key: "k1", after: 0 }, { type: "CLEAR" }, { type: "LOAD_EXAMPLE", exampleId: "e0", title: "x", story: {} },
    ];
    for (const a of edits) expect(run(hydrated(), a).questionsStale).toBe(true);
  });

  it("trả lời câu hỏi hoặc sửa 6 RÕ không làm câu hỏi cũ; ASKED xoá cờ theo server", () => {
    const s = run(hydrated(), { type: "ANSWER", questionId: "bank.review", choice: "B" }, { type: "EDIT_SIX_CLEAR", field: "budget", value: "x" });
    expect(s.questionsStale).toBe(false);
    const stale = run(hydrated(), { type: "SET_TITLE", title: "x" });
    const asked = run(stale, { type: "ASKED", result: { intake: intake({ revision: 7 }), askback: detail().askback, duplicate_check: { check_id: "c", checked_at: "", input_hash: "h", level: "none", status: "ok", note: null, candidates: [] } } });
    expect(asked.questionsStale).toBe(false);
    expect(asked.revision).toBe(7);
    expect(asked.duplicateCheck?.check_id).toBe("c");
  });
});

describe("luật 2 — đếm sửa / đã lưu theo phần", () => {
  it("SAVED chỉ xoá 'chưa lưu' tới lần sửa đã gửi; gõ tiếp trong lúc lưu vẫn còn chưa lưu", () => {
    let s = run(hydrated(), { type: "SET_TITLE", title: "a" });
    const sent = s.edits.story;
    s = run(s, { type: "SET_TITLE", title: "ab" }, { type: "SAVED", part: "story", upTo: sent, revision: 6 });
    expect(isDirty(s, "story")).toBe(true);
    expect(s.revision).toBe(6);
    s = run(s, { type: "SAVED", part: "story", upTo: s.edits.story });
    expect(isDirty(s, "story")).toBe(false);
  });

  it("mỗi phần đếm riêng: lưu lời kể không xoá chưa-lưu của câu trả lời / 6 RÕ; SAVED cũ không lùi số đã lưu", () => {
    let s = run(hydrated(), { type: "SET_TITLE", title: "a" }, { type: "ANSWER", questionId: "bank.review", choice: "B" }, { type: "EDIT_SIX_CLEAR", field: "budget", value: "x" });
    s = run(s, { type: "SAVED", part: "story", upTo: s.edits.story });
    expect([isDirty(s, "story"), isDirty(s, "answers"), isDirty(s, "sixClear")]).toEqual([false, true, true]);
    const savedStory = s.saved.story;
    s = run(s, { type: "SAVED", part: "story", upTo: 0 });
    expect(s.saved.story).toBe(savedStory);
  });

  it("SAVE_FAILED giữ câu lỗi; SAVED xoá nó; SAVED của six-clear nhận phiếu + revision server trả (D5)", () => {
    let s = run(hydrated(), { type: "SAVE_FAILED", message: "Chưa lưu được" });
    expect(s.saveError).toBe("Chưa lưu được");
    const next = sixRo({ budget: { value: "BE", state: "override", stale: true } });
    s = run(s, { type: "SAVED", part: "sixClear", upTo: 0, sixRo: next, revision: 11 });
    expect(s.saveError).toBeNull();
    expect(s.sixRo).toBe(next);
    expect(s.revision).toBe(11);
  });

  it("#3237: HYDRATE bằng bản đọc cũ hơn revision đang giữ ⇒ bỏ qua; cùng / mới hơn ⇒ nhận", () => {
    const s = run(hydrated(), { type: "SET_TITLE", title: "mới" }, { type: "SAVED", part: "story", upTo: 1, intake: intake({ revision: 6, title: "mới" }) });
    expect(run(s, { type: "HYDRATE", detail: detail({ intake: intake({ revision: 5 }) }) })).toBe(s);
    expect(run(s, { type: "HYDRATE", detail: detail({ intake: intake({ revision: 7 }) }) }).revision).toBe(7);
  });

  it("#3237: phiếu draft / chưa có ⇒ CLEAR / LOAD_EXAMPLE / SET_MODE chỉ đánh dấu lời kể (server chưa giữ câu trả lời)", () => {
    const draft = run(initialWorkIntakeState(), { type: "HYDRATE", detail: detail({ intake: intake({ status: "draft", revision: 1 }) }) });
    const acts = [{ type: "CLEAR" }, { type: "LOAD_EXAMPLE", exampleId: "e0", title: "x", story: {} }, { type: "SET_MODE", mode: "shop" }] as WorkIntakeAction[];
    for (const start of [draft, initialWorkIntakeState()]) {
      for (const a of acts) {
        const s = run(start, a);
        expect([isDirty(s, "story"), isDirty(s, "answers"), isDirty(s, "sixClear")]).toEqual([true, false, false]);
      }
    }
  });

  it("CLEAR / LOAD_EXAMPLE đánh dấu chưa lưu cả câu trả lời và 6 RÕ (đã bị xoá phải được ghi về server)", () => {
    for (const a of [{ type: "CLEAR" }, { type: "LOAD_EXAMPLE", exampleId: "e0", title: "x", story: {} }] as WorkIntakeAction[]) {
      const s = run(hydrated(), a);
      expect([isDirty(s, "story"), isDirty(s, "answers"), isDirty(s, "sixClear")]).toEqual([true, true, true]);
      expect(s.answers).toEqual({});
      expect(s.sixClearEdits).toEqual({});
      expect(s.missingFiles).toEqual({});
    }
    expect(run(hydrated(), { type: "LOAD_EXAMPLE", exampleId: "e0", title: "x", story: {} }).exampleId).toBe("e0");
    expect(run(hydrated(), { type: "LOAD_EXAMPLE", exampleId: "e0", title: "x", story: {} }, { type: "CLEAR" }).exampleId).toBeNull();
  });
});

describe("luật 3 — HYDRATE (mở lại / sau 409) giữ phần chưa lưu, nhận revision mới", () => {
  it("không có sửa chưa lưu ⇒ nhận hết từ server", () => {
    const s = hydrated();
    expect(s).toMatchObject({ intakeId: "wi_1", revision: 5, status: "asking", title: "Việc trên server" });
    expect(s.story.pain).toBe("server pain");
    expect(s.answers["bank.review"]?.choice).toBe("A");
    expect(s.missingFiles).toEqual({ k1: "file Bravo" });
  });

  it("409: lời kể đang sửa giữ nguyên, revision lấy từ server, vẫn chưa lưu ⇒ hook gửi lại", () => {
    const local = run(hydrated(), { type: "PATCH_STORY", patch: { pain: "local pain" } });
    const s = run(local, { type: "HYDRATE", detail: detail({ intake: intake({ revision: 9, title: "đổi ở tab khác" }), story: { pain: "server v9" } }) });
    expect(s.revision).toBe(9);
    expect(s.story.pain).toBe("local pain");
    expect(s.title).toBe("Việc trên server");
    expect(isDirty(s, "story")).toBe(true);
    expect(s.questionsStale).toBe(true);
  });

  it("câu trả lời / 6 RÕ chưa lưu giữ nguyên; phần đã lưu nhận bản server", () => {
    const local = run(hydrated(), { type: "ANSWER", questionId: "bank.review", choice: "B" });
    const s = run(local, { type: "HYDRATE", detail: detail({ askback: { ...detail().askback, answers: [{ question_id: "bank.review", choice: "A" }] }, six_ro: sixRo({ budget: { value: "BE", state: "override" } }) }) });
    expect(s.answers["bank.review"]?.choice).toBe("B");
    expect(s.sixClearEdits).toEqual({ budget: "BE" });
    const six = run(hydrated(), { type: "EDIT_SIX_CLEAR", field: "goal.why", value: "tay" }, { type: "HYDRATE", detail: detail({ six_ro: sixRo() }) });
    expect(six.sixClearEdits).toEqual({ "problem.kpi": "KPI server", "goal.why": "tay" });
  });

  it("lời kể rỗng của nháp mới ⇒ đủ khoá + một bước trống; văn phòng mặc định 'mỗi tháng', shop 'mỗi ngày'", () => {
    const s = run(initialWorkIntakeState(), { type: "HYDRATE", detail: detail({ story: {}, intake: intake({ workplace_mode: "fptshop" }) }) });
    expect(s.mode).toBe("fptshop");
    expect(s.story.steps).toEqual([{ key: FIRST_STEP_KEY, where: null, system_name: "", access_link: "", email_mode: null, actions: [""], have_after: "" }]);
    expect(s.story.volume).toEqual({ n: null, per: "day", minutes: null });
    expect(normalizeStory({}, "office").volume.per).toBe("month");
  });

  it("chữ null của server ⇒ chuỗi rỗng; gửi lên: ngày trống ⇒ null (server chỉ nhận ngày thật)", () => {
    const s = hydrated();
    expect(s.story.steps[0]).toMatchObject({ where: "email", system_name: "" });
    expect(storyToWire(s.story).go_live).toEqual({ date: null, why: "" });
    expect(storyToWire({ ...s.story, go_live: { date: "2027-01-15", why: "" } }).go_live?.date).toBe("2027-01-15");
  });

  it("bản server có câu hỏi cũ ⇒ cờ stale theo server", () => {
    const s = run(initialWorkIntakeState(), { type: "HYDRATE", detail: detail({ askback: { ...detail().askback, questions_stale: true } }) });
    expect(s.questionsStale).toBe(true);
  });
});

describe("luật 4 — 6 RÕ: phiếu của server + ô sửa tay (D8)", () => {
  it("HYDRATE nhận phiếu server; ô override là ô sửa tay", () => {
    const s = hydrated();
    expect(s.sixRo?.fields).toHaveLength(15);
    expect(s.sixClearEdits).toEqual({ "problem.kpi": "KPI server" });
  });

  it("phiếu đang hiện = phiếu server + ô đang gõ (⇒ override, kể cả rỗng); ô không sửa giữ đúng bản server", () => {
    const s = run(hydrated(), { type: "EDIT_SIX_CLEAR", field: "goal.users", value: "" });
    const shown = displayedSixRo(s)!.fields;
    expect(shown.find((f) => f.field_id === "goal.users")).toMatchObject({ value: "", state: "override" });
    expect(shown.find((f) => f.field_id === "problem.kpi")).toEqual(s.sixRo!.fields.find((f) => f.field_id === "problem.kpi"));
    expect(shown.find((f) => f.field_id === "budget")).toBe(s.sixRo!.fields.find((f) => f.field_id === "budget"));
    expect(displayedSixRo(initialWorkIntakeState())).toBeNull();
  });
});

describe("luật 5 — câu trả lời", () => {
  it("phương án CUỐI của câu allow_other giữ chữ đã gõ; phương án khác bỏ chữ (D9)", () => {
    let s = run(hydrated(), { type: "ANSWER", questionId: "q", choice: "B" }, { type: "OTHER_TEXT", questionId: "q", text: "ghi chú" });
    expect(s.answers.q).toEqual({ question_id: "q", choice: "B", other_text: "ghi chú" });
    s = run(s, { type: "ANSWER", questionId: "q", choice: "A" });
    expect(s.answers.q).toEqual({ question_id: "q", choice: "A", other_text: null });
    s = run(s, { type: "OTHER_TEXT", questionId: "q", text: "lại" }, { type: "ANSWER", questionId: "q", choice: "B" });
    expect(s.answers.q).toEqual({ question_id: "q", choice: "B", other_text: "lại" });
    expect(run(hydrated(), { type: "ANSWER", questionId: "lạ", choice: "B" }).answers["lạ"]?.other_text).toBeNull();
  });

  it("bước thiếu tệp: bật/tắt theo bước, ghi chú chỉ cho bước đang bật; bỏ một bước ⇒ xoá mọi đánh dấu", () => {
    let s = run(initialWorkIntakeState(), { type: "HYDRATE", detail: detail({ askback: { ...detail().askback, missing_file_notes: null } }) });
    s = run(s, { type: "TOGGLE_MISSING", stepKey: "k1" }, { type: "MISSING_NOTE", stepKey: "k1", text: "file Bravo" }, { type: "MISSING_NOTE", stepKey: "k9", text: "x" });
    expect(s.missingFiles).toEqual({ k1: "file Bravo" });
    expect(isDirty(s, "answers")).toBe(true);
    expect(run(s, { type: "TOGGLE_MISSING", stepKey: "k1" }).missingFiles).toEqual({});
    s = run(s, { type: "ADD_STEP", key: "k2" }, { type: "REMOVE_STEP", key: "k2" });
    expect(s.missingFiles).toEqual({});
  });
});

describe("luật 6 — chế độ (D4)", () => {
  it("trước khi có phiếu: đổi chế độ ⇒ form trống theo chế độ mới, không cần gửi chế độ riêng", () => {
    const s = run(initialWorkIntakeState("office"), { type: "SET_TITLE", title: "x" }, { type: "SET_MODE", mode: "longchau" });
    expect(s.mode).toBe("longchau");
    expect(s.title).toBe("");
    expect(s.story.volume.per).toBe("day");
    expect(s.modeDirty).toBe(false);
  });

  it("đã có phiếu: đổi chế độ ⇒ form trống + modeDirty (lần PUT /story sau gửi kèm); lưu xong ⇒ hết dirty", () => {
    let s = run(hydrated(), { type: "ANSWER", questionId: "q", choice: "A" }, { type: "SET_MODE", mode: "fptshop" });
    expect(s).toMatchObject({ mode: "fptshop", modeDirty: true, answers: {}, missingFiles: {}, sixClearEdits: {} });
    expect([isDirty(s, "story"), isDirty(s, "answers"), isDirty(s, "sixClear")]).toEqual([true, true, true]);
    const kept = run(s, { type: "HYDRATE", detail: detail() });
    expect(kept).toMatchObject({ mode: "fptshop", modeDirty: true });
    s = run(s, { type: "SAVED", part: "story", upTo: s.edits.story, intake: intake({ workplace_mode: "fptshop", revision: 6 }) });
    expect(s.modeDirty).toBe(false);
    expect(run(s, { type: "SET_MODE", mode: "fptshop" })).toBe(s);
  });

  it("#3322: hub — cùng chế độ khác chuỗi là MỘT lần đổi nơi làm (modeDirty), cùng cặp thì không; HYDRATE giữ cặp chưa lưu", () => {
    const hub = run(initialWorkIntakeState(), { type: "HYDRATE", detail: detail({ intake: intake({ tenant_id: "frt", workplace_chain: "fptshop", workplace_chain_name: "FPTShop" }) }) });
    expect(hub).toMatchObject({ mode: "office", chain: "fptshop", modeDirty: false });
    expect(run(hub, { type: "SET_MODE", mode: "office", chain: "fptshop" })).toBe(hub);
    const s = run(hub, { type: "SET_MODE", mode: "office", chain: "long_chau" });
    expect(s).toMatchObject({ mode: "office", chain: "long_chau", modeDirty: true, answers: {} });
    expect(run(s, { type: "HYDRATE", detail: detail() })).toMatchObject({ chain: "long_chau", modeDirty: true });
    const saved = run(s, { type: "SAVED", part: "story", upTo: s.edits.story, intake: intake({ workplace_chain: "long_chau", revision: 6 }) });
    expect(saved.modeDirty).toBe(false);
  });

  it("#3322: tạo phiếu không chọn chuỗi ⇒ nhận chuỗi server đã lưu; đã chọn chuỗi khác thì giữ", () => {
    const fresh = initialWorkIntakeState();
    expect(run(fresh, { type: "CREATED", intake: intake({ workplace_chain: "fptshop" }) }).chain).toBe("fptshop");
    const picked = run(fresh, { type: "SET_MODE", mode: "office", chain: "long_chau" }, { type: "CREATED", intake: intake({ workplace_chain: "long_chau" }) });
    expect(picked.chain).toBe("long_chau");
  });
});

describe("bước + thao tác (P:403-465)", () => {
  it("Enter chèn thao tác trống ngay sau ô hiện tại; × chỉ khi ≥2 thao tác; bỏ bước chỉ khi ≥2 bước", () => {
    let s = run(hydrated(), { type: "SET_ACTION", key: "k1", index: 0, text: "a" }, { type: "INSERT_ACTION", key: "k1", after: 0 }, { type: "SET_ACTION", key: "k1", index: 1, text: "c" }, { type: "INSERT_ACTION", key: "k1", after: 0 });
    expect(s.story.steps[0]!.actions).toEqual(["a", "", "c"]);
    s = run(s, { type: "REMOVE_ACTION", key: "k1", index: 1 });
    expect(s.story.steps[0]!.actions).toEqual(["a", "c"]);
    const single = run(hydrated(), { type: "REMOVE_ACTION", key: "k1", index: 0 });
    expect(single.story.steps[0]!.actions).toEqual(["gửi"]);
    expect(run(hydrated(), { type: "REMOVE_STEP", key: "k1" }).story.steps).toHaveLength(1);
  });

  it("thêm bước dùng id caller đưa, trùng id ⇒ bỏ qua; bước lạ ⇒ không đổi gì", () => {
    const s = run(hydrated(), { type: "ADD_STEP", key: "k2" });
    expect(s.story.steps.map((x) => x.key)).toEqual(["k1", "k2"]);
    expect(run(s, { type: "ADD_STEP", key: "k2" })).toBe(s);
    expect(run(s, { type: "PATCH_STEP", key: "nope", patch: { where: "email" } })).toBe(s);
  });

  it("tệp: thêm / bỏ theo id từ server", () => {
    const att = { attachment_id: "a1", intake_id: "wi_1", event_id: null, step_key: "k1", role: "input" as const, file_name: "x.csv", content_type: "text/csv", size_bytes: 1, sha256: "h", source_link: null, created_at: "" };
    const s = run(hydrated(), { type: "FILES_ADDED", attachments: [att], revision: 6 });
    expect(s.attachments).toEqual([att]);
    expect(run(s, { type: "FILE_REMOVED", attachmentId: "a1", revision: 7 }).attachments).toEqual([]);
  });

  it("luật 8 (D34): thêm / gỡ tệp nhận revision server trả (lần lưu sau gửi đúng expected_revision)", () => {
    const att = { attachment_id: "a1", intake_id: "wi_1", event_id: null, step_key: "k1", role: "input" as const, file_name: "x.csv", content_type: "text/csv", size_bytes: 1, sha256: "h", source_link: null, created_at: "" };
    const before = hydrated().revision;
    const added = run(hydrated(), { type: "FILES_ADDED", attachments: [att], revision: 41 });
    expect(before).not.toBe(41);
    expect(added.revision).toBe(41);
    expect(isDirty(added, "story")).toBe(false);
    expect(run(added, { type: "FILE_REMOVED", attachmentId: "a1", revision: 42 }).revision).toBe(42);
  });

  it("ack trùng nhận revision mới của phiếu", () => {
    const ack = { check_id: "c", choice: "proceed_different" as const, target_ref: null, note: "khác", at: "" };
    const s = run(hydrated(), { type: "DUPLICATE_ACKED", ack, intake: intake({ revision: 8 }) });
    expect(s.duplicateAck).toEqual(ack);
    expect(s.revision).toBe(8);
  });

  it("hasFormData (OQ-11): form trống ⇒ false; BẤT KỲ ô lời kể nào khác trống ⇒ true (không chỉ tên/bước, F-4)", () => {
    const empty = initialWorkIntakeState("office");
    expect(hasFormData(empty)).toBe(false);
    expect(hasFormData(run(empty, { type: "SET_MODE", mode: "fptshop" }))).toBe(false);
    const filled: WorkIntakeAction[] = [
      { type: "PATCH_STORY", patch: { volume: { n: 5, per: "month", minutes: null } } },
      { type: "PATCH_STORY", patch: { volume: { n: null, per: "month", minutes: 30 } } },
      { type: "PATCH_STORY", patch: { recipient: "Nhóm kế toán" } },
      { type: "PATCH_STORY", patch: { pain: "dò tay" } },
      { type: "PATCH_STORY", patch: { run_mode: { kind: "manual", detail: "" } } },
      { type: "PATCH_STORY", patch: { go_live: { date: "", why: "quyết toán" } } },
      { type: "PATCH_STEP", key: FIRST_STEP_KEY, patch: { have_after: "file" } },
      { type: "SET_TITLE", title: "Việc" },
    ];
    for (const action of filled) expect(hasFormData(run(empty, action))).toBe(true);
  });
});

describe("luật 7 — pii_attested là của server (D31)", () => {
  const att = { attachment_id: "a9", intake_id: "wi_1", event_id: null, step_key: "k1", role: "input" as const, file_name: "y.csv", content_type: "text/csv", size_bytes: 1, sha256: "h", source_link: null, created_at: "" };
  const attested = () => run(initialWorkIntakeState("office"), { type: "HYDRATE", detail: detail({ story: { ...detail().story, pii_attested: true } }) });

  it("thêm tệp ⇒ xác nhận cũ hết hiệu lực (server xoá), không tính là sửa của người gửi", () => {
    const s = attested();
    expect(s.story.pii_attested).toBe(true);
    const next = run(s, { type: "FILES_ADDED", attachments: [att], revision: 9 });
    expect(next.story.pii_attested).toBe(false);
    expect(isDirty(next, "story")).toBe(false);
    expect(storyToWire(run(next, { type: "PATCH_STORY", patch: { pain: "x" } }).story).pii_attested).toBe(false);
  });

  it("HYDRATE khi lời kể đang có sửa chưa lưu vẫn nhận pii_attested của server (409 không gửi lại xác nhận cũ)", () => {
    const dirty = run(attested(), { type: "PATCH_STORY", patch: { pain: "đang gõ" } });
    const s = run(dirty, { type: "HYDRATE", detail: detail({ story: { ...detail().story, pii_attested: false } }) });
    expect(s.story.pain).toBe("đang gõ");
    expect(s.story.pii_attested).toBe(false);
  });
});
