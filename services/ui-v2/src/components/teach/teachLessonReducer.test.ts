/**
 * teach-compose-v2 T-23 — sub-reducer bài dạy ghép trong `teachReducer` (INV-1, R-28, D-32).
 *
 * Đỏ khi gỡ: bỏ chặn bản cũ ⇒ "GET chậm không đè"; bỏ `lessonOnDraftHydrated` ⇒ "bản nháp mới
 * hơn ⇒ đọc lại"; bỏ nhánh `LIVE_DRAFT_STALE` ⇒ "cửa kia ghi trước"; bỏ `lessonAfterTurn` ⇒
 * "lượt hội thoại xong"; thêm Web Storage vào file bài dạy ⇒ test grep đỏ.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { initialTeachState, teachReducer, type TeachState } from "@/components/teach/teachReducer";
import {
  initialTeachLessonState, LESSON_STALE_MESSAGE, reduceLesson,
} from "@/components/teach/teachLessonReducer";
import type { TeachDraft } from "@/lib/teachApi";
import { t } from "@/lib/i18n";
import type { TeachLoopView } from "@/lib/teachLessonApi";

function view(version: number, extra: Partial<TeachLoopView> = {}): TeachLoopView {
  return {
    phase: "skills", cursor: "stp_a", ir_digest: `ir_${version}`, draft_version: version,
    skills: [{
      element_id: "stp_a", letter: "A", name: "Lọc đơn lỗi", kind: "clean", state: "testing", corrections: 0,
      explanation: { inputs: [], rule_text: "Giữ dòng Trạng thái = Lỗi", output: ["Mã đơn"] },
      element_digest: "e1", open_questions: [],
    }],
    resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: "u", draft_version: version },
    pending_route: null, pending_unlock: null, ...extra,
  };
}

function withLesson(state: TeachState, v: TeachLoopView): TeachState {
  return teachReducer(state, { type: "LESSON_HYDRATE", view: v });
}

describe("reduceLesson", () => {
  it("nạp LoopView; null ⇒ phiên không dạy theo vòng", () => {
    const loaded = reduceLesson(initialTeachLessonState, { type: "LESSON_HYDRATE", view: view(3) });
    expect(loaded.available).toBe(true);
    expect(loaded.view?.draft_version).toBe(3);
    expect(reduceLesson(loaded, { type: "LESSON_HYDRATE", view: null }).available).toBe(false);
  });

  it("GET chậm (version nhỏ hơn) không đè kết quả thao tác vừa xong", () => {
    const fresh = reduceLesson(initialTeachLessonState, { type: "LESSON_HYDRATE", view: view(5) });
    expect(reduceLesson(fresh, { type: "LESSON_HYDRATE", view: view(4) })).toBe(fresh);
  });

  it("409 stale ⇒ câu báo còn sau khi bản đọc lại về (chỉ thao tác kế tiếp mới xoá)", () => {
    // Đỏ khi LESSON_HYDRATE xoá error: câu "em đã nạp lại" mất đúng lúc bản nạp lại về (#1960).
    const shown = reduceLesson(initialTeachLessonState, { type: "LESSON_HYDRATE", view: view(3) });
    const stale = reduceLesson(shown, { type: "LESSON_STALE" });
    const reloaded = reduceLesson(stale, { type: "LESSON_HYDRATE", view: view(5) });
    expect(reloaded.view?.draft_version).toBe(5);
    expect(reloaded.error).toBe(t(LESSON_STALE_MESSAGE));
    expect(reduceLesson(reloaded, { type: "LESSON_ERROR_CLEARED" }).error).toBeNull();
  });

  it("lỗi của thao tác còn khi bảng tự đọc lại (SKILL_TEST_STALE)", () => {
    const shown = reduceLesson(initialTeachLessonState, { type: "LESSON_HYDRATE", view: view(3) });
    const failed = reduceLesson(shown, { type: "LESSON_FAILED", message: "vừa đổi sau lần kiểm tra" });
    expect(reduceLesson(failed, { type: "LESSON_HYDRATE", view: view(4) }).error).toBe("vừa đổi sau lần kiểm tra");
  });

  it("409 stale ⇒ xin đọc lại + nói rõ", () => {
    const stale = reduceLesson(initialTeachLessonState, { type: "LESSON_STALE" });
    expect(stale.reloadNonce).toBe(1);
    expect(stale.error).toBe(t(LESSON_STALE_MESSAGE));
  });

  it("kỹ năng đang xem bị bỏ ⇒ về theo con trỏ", () => {
    let state = reduceLesson(initialTeachLessonState, { type: "LESSON_HYDRATE", view: view(1) });
    state = reduceLesson(state, { type: "LESSON_SELECT", elementId: "stp_a" });
    expect(state.selected).toBe("stp_a");
    state = reduceLesson(state, { type: "LESSON_HYDRATE", view: view(2, { skills: [] }) });
    expect(state.selected).toBeNull();
  });
});

describe("ghép trong teachReducer (INV-1)", () => {
  it("LESSON_* đi qua writer duy nhất, không chạm phần khác", () => {
    const next = withLesson(initialTeachState, view(2));
    expect(next.lesson.view?.cursor).toBe("stp_a");
    expect(next.draft).toBe(initialTeachState.draft);
  });

  it("bản nháp phiên mới hơn LoopView ⇒ đọc lại LoopView; bằng/cũ ⇒ không", () => {
    const state = withLesson(initialTeachState, view(4));
    const same = teachReducer(state, { type: "HYDRATE", draft: { session_id: "ts", draft_version: 4 } as TeachDraft });
    expect(same.lesson.reloadNonce).toBe(0);
    const newer = teachReducer(state, { type: "HYDRATE", draft: { session_id: "ts", draft_version: 5 } as TeachDraft });
    expect(newer.lesson.reloadNonce).toBe(1);
  });

  it("cửa kia ghi trước (LIVE_DRAFT_STALE) ⇒ LoopView cũng đọc lại", () => {
    const state = teachReducer(withLesson(initialTeachState, view(4)), { type: "LIVE_DRAFT_STALE" });
    expect(state.lesson.reloadNonce).toBe(1);
  });

  it("lượt hội thoại xong trên phiên dạy theo vòng ⇒ đọc lại (lời sửa là IrEdit ở server)", () => {
    const sent = teachReducer(withLesson(initialTeachState, view(4)), { type: "TURN_SENT", message: "chỉ giữ đơn lỗi" });
    const done = teachReducer(sent, { type: "TURN_DONE", reply: "ok", suggestions: [], turnId: "t1" });
    expect(done.lesson.reloadNonce).toBe(1);
    // Phiên không dạy theo vòng: không đọc gì thêm.
    const plain = teachReducer(teachReducer(initialTeachState, { type: "TURN_SENT", message: "x" }),
      { type: "TURN_DONE", reply: "ok", suggestions: [], turnId: "t2" });
    expect(plain.lesson.reloadNonce).toBe(0);
  });
});

describe("R-28 — không Web Storage giữ state bài dạy", () => {
  it.each([
    "components/teach/teachLessonReducer.ts", "components/teach/teachLessonModel.ts",
    "components/teach/TeachLessonPanel.tsx", "components/teach/TeachSkillCard.tsx",
    "components/teach/TeachSkillTestTable.tsx", "components/teach/TeachWiringPanel.tsx",
    "components/teach/TeachProcessGraph.tsx", "components/teach/TeachExamPanel.tsx",
    "components/teach/TeachRouteConfirm.tsx", "lib/teachLessonApi.ts",
  ])("%s", (file) => {
    const text = readFileSync(join(process.cwd(), "src", file), "utf8");
    expect(text).not.toMatch(/\b(localStorage|sessionStorage|indexedDB)\s*[.[]/);
  });
});
