/**
 * Bài dạy theo vòng thầy–trò → state (spec `teach-compose-v2` R-26 · R-28; D-29 · D-32).
 *
 * KHÔNG phải state container thứ hai: `teachReducer` (writer DUY NHẤT, rules §3.4 INV-1) ủy các
 * hành động `LESSON_*` cho hàm thuần dưới đây — tách file vì ngân sách dòng (§6.2), cùng mẫu
 * `teachLiveReducer` / `teachDeviceReducer`.
 *
 * Nguồn sự thật là **trạng thái bài dạy phía server** (`process_ir.loop`, đọc qua
 * `GET /teach/{id}/lesson` = LoopView). Ở đây chỉ giữ BẢN ĐANG THẤY của nó + vài thứ tạm của
 * giao diện. Không gì ở đây được ghi vào localStorage/sessionStorage (R-28): dạy tiếp trên
 * trình duyệt/thiết bị khác = mở trang ⇒ đọc LoopView ⇒ `LESSON_HYDRATE`.
 *
 * Luật hợp nhất (sống ở ĐÂY, không ở component):
 *   • Bản cũ không đè bản mới: một LoopView có `draft_version` nhỏ hơn bản đang giữ bị bỏ (một GET
 *     chậm về sau kết quả của chính thao tác vừa bấm).
 *   • 409 `DRAFT_VERSION_STALE` (cửa kia đã ghi) ⇒ `LESSON_STALE` ⇒ xin nạp lại (`reloadNonce`) và
 *     nói rõ — không ghi đè im lặng.
 *   • Bản nháp phiên được nạp lại với version mới hơn LoopView, hay một lượt hội thoại vừa xong
 *     (lời sửa đi qua chat ⇒ IrEdit ở server) ⇒ LoopView cũ hết hiệu lực ⇒ nạp lại.
 */
import type { TeachLoopView } from "@/lib/teachLessonApi";
import { defineMessages, t } from "@/lib/i18n";

export interface TeachLessonState {
  /** LoopView đang thấy; `null` = chưa đọc, hoặc phiên không dạy theo vòng. */
  view: TeachLoopView | null;
  /** `true` khi server đã trả LoopView; `false` = phiên không phải bài dạy theo vòng (404). */
  available: boolean | null;
  /** Kỹ năng người dạy đang xem (bấm chữ cái / node đồ thị / "Xem lại D"); `null` = theo con trỏ. */
  selected: string | null;
  /** Lỗi của thao tác bài dạy gần nhất (chữ tiếng Việt). */
  error: string | null;
  /** Tăng ⇒ khung bài dạy đọc lại `GET /teach/{id}/lesson`. */
  reloadNonce: number;
}

export const initialTeachLessonState: TeachLessonState = {
  view: null, available: null, selected: null, error: null, reloadNonce: 0,
};

export type TeachLessonAction =
  /** Kết quả `GET /teach/{id}/lesson` (hoặc của một thao tác bài dạy — mọi cửa trả LoopView). */
  | { type: "LESSON_HYDRATE"; view: TeachLoopView | null }
  | { type: "LESSON_FAILED"; message: string }
  /** 409 `DRAFT_VERSION_STALE` ⇒ nạp lại rồi để người dạy làm lại trên bản mới. */
  | { type: "LESSON_STALE" }
  | { type: "LESSON_SELECT"; elementId: string | null }
  | { type: "LESSON_ERROR_CLEARED" };

const LESSON_ACTIONS = new Set(["LESSON_HYDRATE", "LESSON_FAILED", "LESSON_STALE", "LESSON_SELECT", "LESSON_ERROR_CLEARED"]);

export function isLessonAction(action: { type: string }): action is TeachLessonAction {
  return LESSON_ACTIONS.has(action.type);
}

export const LESSON_STALE_MESSAGE = defineMessages({
  stale: { id: "teach.lesson-reducer.stale", defaultMessage: "Bài dạy vừa được cập nhật ở nơi khác — em đã nạp lại, anh/chị xem rồi thao tác lại nhé.", description: "Lỗi bài dạy: bản đang thấy đã cũ (409), đã nạp lại" },
}).stale;

/** Xin đọc lại LoopView (bản nháp phiên đổi, lượt hội thoại xong, 409 của cửa kia). */
export function lessonReload(lesson: TeachLessonState): TeachLessonState {
  return { ...lesson, reloadNonce: lesson.reloadNonce + 1 };
}

/**
 * `HYDRATE` của bản nháp phiên: version mới hơn LoopView đang thấy ⇒ LoopView đã cũ ⇒ đọc lại.
 * Chưa có LoopView ⇒ không đổi (lần đọc đầu đang/ sẽ chạy).
 */
export function lessonOnDraftHydrated(lesson: TeachLessonState, draftVersion: number | undefined): TeachLessonState {
  const seen = lesson.view?.draft_version;
  if (typeof seen !== "number" || typeof draftVersion !== "number" || draftVersion <= seen) return lesson;
  return lessonReload(lesson);
}

/** Thuần: cùng (state, action) ⇒ cùng kết quả. */
export function reduceLesson(lesson: TeachLessonState, action: TeachLessonAction): TeachLessonState {
  switch (action.type) {
    case "LESSON_HYDRATE": {
      const { view } = action;
      if (view === null) return { ...lesson, view: null, available: false, selected: null };
      const current = lesson.view;
      if (current && view.draft_version < current.draft_version) return lesson;
      // Kỹ năng đang xem không còn (bị bỏ) ⇒ về theo con trỏ.
      const selected = lesson.selected && view.skills.some((skill) => skill.element_id === lesson.selected)
        ? lesson.selected : null;
      // `error` stays: a reload is often the one an error asked for (409 stale, test digest stale), so
      // clearing it here would erase the message at the moment it becomes true. The next action clears it.
      return { ...lesson, view, available: true, selected };
    }
    case "LESSON_FAILED":
      return { ...lesson, error: action.message };
    case "LESSON_STALE":
      return { ...lessonReload(lesson), error: t(LESSON_STALE_MESSAGE) };
    case "LESSON_SELECT":
      return { ...lesson, selected: action.elementId };
    case "LESSON_ERROR_CLEARED":
      return { ...lesson, error: null };
    default:
      return lesson;
  }
}
