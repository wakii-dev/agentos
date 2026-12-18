/**
 * Bản nháp "Đăng ký Oshin số" — **state container DUY NHẤT** của cả 3 bước (spec work-intake R-19, T-15; bài
 * học INV-1 của `components/teach/teachReducer.ts:1-25`). Nguồn sự thật bền là phiếu trên server
 * (`GET /work-intake/{id}`); trong FE chỉ reducer thuần này ghi: lời kể, tệp theo bước, câu hỏi + trả lời,
 * ghi chú tệp còn thiếu, phiếu 6 RÕ server trả + ô sửa tay, kết quả/ack kiểm trùng, trạng thái lưu. Component
 * không giữ `useState` song song cho những thứ này; hook `useWorkIntakeDraft` chỉ làm I/O.
 *
 * Luật hợp nhất (mỗi luật một test đỏ khi gỡ, `workIntakeReducer.test.ts`):
 *  1. Sửa lời kể khi đã có câu hỏi ⇒ `questionsStale` (server dựng lại câu hỏi ở lần "Gửi cho Oshin số" sau).
 *  2. Mỗi phần (story / answers / sixClear) đếm lần sửa (`edits`) và lần đã lưu (`saved`): `SAVED` chỉ xoá
 *     "chưa lưu" tới đúng lần sửa đã gửi, nên gõ tiếp trong lúc đang lưu không bị coi là đã lưu.
 *  3. `HYDRATE` (mở lại, hoặc sau 409 `WORK_INTAKE_STALE_REVISION`) nhận `revision` + mọi thứ của server, NHƯNG
 *     giữ phần đang có sửa chưa lưu ⇒ hook gửi lại phần đó trên revision mới, không mất chữ đang gõ.
 *  4. 6 RÕ (D8): phiếu là của server (`sixRo`, chiếu bởi BE `six_ro.project`); state chỉ thêm ô sửa tay
 *     (`sixClearEdits`) để ô đang gõ hiện ngay. Server trả ô `override` ⇒ đó là ô sửa tay.
 *  5. Câu trả lời (D9): phương án CUỐI của câu `allow_other` mở ô chữ; chọn phương án khác bỏ chữ đã gõ.
 *  6. Đổi chế độ (D4): form trống theo chế độ mới; khi đã có phiếu, chế độ mới đi cùng lời kể trống ở lần
 *     `PUT /story` sau (`modeDirty`). Hộp xác nhận (OQ-11) là việc của component.
 *  7. `pii_attested` (D31) là của server: `FILES_ADDED` xoá nó (server làm đúng vậy khi nhận tệp), `HYDRATE` luôn
 *     nhận giá trị server kể cả khi lời kể đang sửa. Chỉ hộp xác nhận của bước 3 đặt lại `true`.
 *  8. Thêm / gỡ tệp tăng `revision` (D34): `FILES_ADDED` / `FILE_REMOVED` mang revision server trả, như `SAVED`.
 */
import type {
  AskBackQuestion, DuplicateCheck, WorkIntake, WorkIntakeAnswer, WorkIntakeAskResult, WorkIntakeAttachment,
  WorkIntakeDetail, WorkIntakeDuplicateAck, WorkIntakeSixClear, WorkIntakeSixClearFieldId, WorkIntakeStatus,
  WorkIntakeStory, WorkIntakeStoryBody, WorkIntakeStoryStep, WorkIntakeStoryWireStep, WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";
import { openOption, SENDABLE } from "@/components/workIntake/workIntakeModel";

export type DraftPart = "story" | "answers" | "sixClear";

export interface WorkIntakeDraftState {
  intakeId: string | null;
  /** Gửi lại làm `expected_revision`; `null` trước khi có phiếu. */
  revision: number | null;
  status: WorkIntakeStatus | null;
  mode: WorkIntakeWorkplaceMode;
  /** Chuỗi của nơi làm (slug tenant); `null` = chưa chọn (phiếu mới) ⇒ server lấy chuỗi duy nhất của chế độ. */
  chain: string | null;
  /** Nơi làm (chế độ HOẶC chuỗi) đã đổi so với phiếu trên server ⇒ lần `PUT /story` sau gửi kèm `workplace_mode` + `workplace_chain` (D4). */
  modeDirty: boolean;
  title: string;
  story: WorkIntakeStoryBody;
  /** Ví dụ mẫu đang nạp (chip ví dụ sáng, prototype `ex`); trạng thái hiển thị, không lưu. */
  exampleId: string | null;
  /** Tệp đã lưu trên server (nguồn của "file theo bước": `step_key` + `role`). */
  attachments: WorkIntakeAttachment[];
  questions: AskBackQuestion[];
  questionsStale: boolean;
  answers: Record<string, WorkIntakeAnswer>;
  /** Bước được đánh dấu thiếu tệp ⇒ tên tệp còn thiếu gõ tay (`missing_file_notes`, D6). */
  missingFiles: Record<string, string>;
  /** Phiếu 6 RÕ server chiếu (D8); `null` khi chưa đọc. */
  sixRo: WorkIntakeSixClear | null;
  sixClearEdits: Partial<Record<WorkIntakeSixClearFieldId, string>>;
  duplicateCheck: DuplicateCheck | null;
  duplicateAck: WorkIntakeDuplicateAck | null;
  edits: Record<DraftPart, number>;
  saved: Record<DraftPart, number>;
  /** Lỗi lưu gần nhất (câu cho người dùng) — tạm thời, không phải nguồn sự thật. */
  saveError: string | null;
}

export type WorkIntakeAction =
  | { type: "HYDRATE"; detail: WorkIntakeDetail }
  | { type: "SET_MODE"; mode: WorkIntakeWorkplaceMode; chain?: string | null }
  | { type: "LOAD_EXAMPLE"; exampleId: string; title: string; story: WorkIntakeStory }
  | { type: "CLEAR" }
  | { type: "SET_TITLE"; title: string }
  | { type: "PATCH_STORY"; patch: Partial<Omit<WorkIntakeStoryBody, "steps">> }
  | { type: "ADD_STEP"; key: string }
  | { type: "REMOVE_STEP"; key: string }
  | { type: "PATCH_STEP"; key: string; patch: Partial<Omit<WorkIntakeStoryStep, "key" | "actions">> }
  | { type: "SET_ACTION"; key: string; index: number; text: string }
  | { type: "INSERT_ACTION"; key: string; after: number }
  | { type: "REMOVE_ACTION"; key: string; index: number }
  | { type: "CREATED"; intake: WorkIntake }
  | { type: "FILES_ADDED"; attachments: WorkIntakeAttachment[]; revision: number }
  | { type: "FILE_REMOVED"; attachmentId: string; revision: number }
  | { type: "ASKED"; result: WorkIntakeAskResult }
  | { type: "ANSWER"; questionId: string; choice: string }
  | { type: "OTHER_TEXT"; questionId: string; text: string }
  | { type: "TOGGLE_MISSING"; stepKey: string }
  | { type: "MISSING_NOTE"; stepKey: string; text: string }
  | { type: "EDIT_SIX_CLEAR"; field: WorkIntakeSixClearFieldId; value: string }
  | { type: "DUPLICATE_CHECKED"; check: DuplicateCheck }
  | { type: "DUPLICATE_ACKED"; ack: WorkIntakeDuplicateAck; intake: WorkIntake }
  | { type: "SAVED"; part: DraftPart; upTo: number; intake?: WorkIntake; revision?: number; sixRo?: WorkIntakeSixClear }
  | { type: "SAVE_FAILED"; message: string };

/** Bước rỗng (một ô thao tác trống, như `normStep`, P:403). */
export const emptyStep = (key: string): WorkIntakeStoryStep => ({
  key, where: null, system_name: "", access_link: "", email_mode: null, actions: [""], have_after: "",
});

/** Bước đầu của form trống — id cố định để reducer thuần; bước thêm sau mang id do caller sinh. */
export const FIRST_STEP_KEY = "step-1";

/** Lời kể trống theo chế độ: văn phòng mặc định "mỗi tháng", shop/nhà thuốc "mỗi ngày" (P:450). */
export function emptyStory(mode: WorkIntakeWorkplaceMode): WorkIntakeStoryBody {
  return {
    steps: [emptyStep(FIRST_STEP_KEY)],
    pain: "",
    volume: { n: null, per: mode === "office" ? "month" : "day", minutes: null },
    run_mode: { kind: null, detail: "" },
    go_live: { date: "", why: "" },
    recipient: "",
    pic_name: "",
    teacher_name: "",
    pii_attested: false,
    extra: "",
  };
}

const str = (value: string | null | undefined): string => value ?? "";

function normalizeStep(s: WorkIntakeStoryWireStep): WorkIntakeStoryStep {
  return {
    key: s.key, where: s.where ?? null, system_name: str(s.system_name), access_link: str(s.access_link),
    email_mode: s.email_mode ?? null, actions: s.actions?.length ? [...s.actions] : [""], have_after: str(s.have_after),
  };
}

/** Lời kể của server (`{}` cho nháp mới, chữ nullable) ⇒ đủ khoá; bước không có thao tác ⇒ một ô trống. */
export function normalizeStory(story: WorkIntakeStory, mode: WorkIntakeWorkplaceMode): WorkIntakeStoryBody {
  const base = emptyStory(mode);
  return {
    steps: story.steps?.length ? story.steps.map(normalizeStep) : base.steps,
    pain: str(story.pain),
    volume: {
      n: story.volume?.n ?? null, per: story.volume?.per ?? base.volume.per, minutes: story.volume?.minutes ?? null,
    },
    run_mode: { kind: story.run_mode?.kind ?? null, detail: str(story.run_mode?.detail) },
    go_live: { date: str(story.go_live?.date), why: str(story.go_live?.why) },
    recipient: str(story.recipient),
    pic_name: str(story.pic_name),
    teacher_name: str(story.teacher_name),
    pii_attested: story.pii_attested ?? false,
    extra: str(story.extra),
  };
}

/** Lời kể của form ⇒ body hợp đồng (ngày trống là `null`: server chỉ nhận ngày YYYY-MM-DD thật). */
export function storyToWire(story: WorkIntakeStoryBody): WorkIntakeStory {
  return { ...story, go_live: { date: story.go_live.date || null, why: story.go_live.why } };
}

const ZERO: Record<DraftPart, number> = { story: 0, answers: 0, sixClear: 0 };

export function initialWorkIntakeState(mode: WorkIntakeWorkplaceMode = "office"): WorkIntakeDraftState {
  return {
    intakeId: null, revision: null, status: null, mode, chain: null, modeDirty: false, title: "", story: emptyStory(mode),
    exampleId: null, attachments: [], questions: [], questionsStale: false, answers: {}, missingFiles: {},
    sixRo: null, sixClearEdits: {}, duplicateCheck: null, duplicateAck: null, edits: { ...ZERO }, saved: { ...ZERO },
    saveError: null,
  };
}

/** So sâu hai giá trị JSON (lời kể chỉ có chuỗi / số / null / mảng / object thường). */
function sameJson(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length
    && ka.every((k) => sameJson((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]));
}

/**
 * Form đã có dữ liệu (OQ-11: đổi chế độ xoá form ⇒ hỏi trước): tên việc, tệp, ví dụ đang nạp, câu trả lời / ghi
 * chú tệp / ô 6 RÕ sửa tay, hoặc lời kể khác lời kể trống của chế độ hiện tại ở BẤT KỲ ô nào (so sâu với
 * `emptyStory(mode)` — không liệt kê tay từng ô, ô mới của lời kể tự được tính).
 */
export function hasFormData(state: WorkIntakeDraftState): boolean {
  const keyless = (story: WorkIntakeStoryBody) => ({ ...story, steps: story.steps.map((s) => ({ ...s, key: "" })) });
  return state.title.trim() !== "" || state.attachments.length > 0 || state.exampleId !== null
    || Object.keys(state.answers).length > 0 || Object.keys(state.missingFiles).length > 0
    || Object.keys(state.sixClearEdits).length > 0
    || !sameJson(keyless(state.story), keyless(emptyStory(state.mode)));
}

/** Phần này có sửa chưa lưu. */
export const isDirty = (state: WorkIntakeDraftState, part: DraftPart): boolean => state.edits[part] > state.saved[part];

const bump = (state: WorkIntakeDraftState, part: DraftPart): Record<DraftPart, number> =>
  ({ ...state.edits, [part]: state.edits[part] + 1 });

/** Mọi sửa lời kể đi qua đây: đếm lần sửa + luật 1 (câu hỏi cũ). */
function editStory(state: WorkIntakeDraftState, next: Partial<WorkIntakeDraftState>): WorkIntakeDraftState {
  const merged = { ...state, ...next };
  return { ...merged, edits: bump(merged, "story"), questionsStale: state.questionsStale || state.questions.length > 0 };
}

function mapStep(state: WorkIntakeDraftState, key: string, fn: (s: WorkIntakeStoryStep) => WorkIntakeStoryStep): WorkIntakeDraftState {
  if (!state.story.steps.some((s) => s.key === key)) return state;
  return editStory(state, { story: { ...state.story, steps: state.story.steps.map((s) => (s.key === key ? fn(s) : s)) } });
}

function editAnswer(state: WorkIntakeDraftState, questionId: string, answer: WorkIntakeAnswer): WorkIntakeDraftState {
  return { ...state, answers: { ...state.answers, [questionId]: answer }, edits: bump(state, "answers") };
}

const answersById = (answers: readonly WorkIntakeAnswer[]): Record<string, WorkIntakeAnswer> =>
  Object.fromEntries(answers.map((a) => [a.question_id, a]));

function fromIntake(intake: WorkIntake): Partial<WorkIntakeDraftState> {
  return { intakeId: intake.intake_id, revision: intake.revision, status: intake.status };
}

/**
 * Bản trống giữ chế độ + phiếu (CLEAR / LOAD_EXAMPLE / SET_MODE): xoá câu trả lời, ghi chú tệp, ô sửa tay (P:450).
 * Chỉ đánh dấu answers / sixClear "chưa lưu" khi server đang giữ phần đó (`SENDABLE`); ngoài tập đó server không có
 * gì để xoá và cửa lưu trả 409 (#3237).
 */
function resetBody(state: WorkIntakeDraftState): Partial<WorkIntakeDraftState> {
  const held = state.status !== null && SENDABLE.includes(state.status) ? 1 : 0;
  return {
    answers: {}, missingFiles: {}, sixClearEdits: {},
    edits: { story: state.edits.story, answers: state.edits.answers + held, sixClear: state.edits.sixClear + held },
  };
}

export function workIntakeReducer(state: WorkIntakeDraftState, action: WorkIntakeAction): WorkIntakeDraftState {
  switch (action.type) {
    case "HYDRATE": {
      const { detail } = action;
      // Bản đọc CŨ hơn revision đang giữ (đọc chạy song song với một lần lưu đã xong) không được ghi đè (#3237).
      if (state.intakeId === detail.intake.intake_id && state.revision !== null && detail.intake.revision < state.revision) return state;
      const keepStory = isDirty(state, "story");
      const keepAnswers = isDirty(state, "answers");
      const keepSix = isDirty(state, "sixClear");
      const mode = keepStory && state.modeDirty ? state.mode : detail.intake.workplace_mode;
      const chain = keepStory && state.modeDirty ? state.chain : detail.intake.workplace_chain;
      const serverEdits = Object.fromEntries(
        detail.six_ro.fields.filter((f) => f.state === "override").map((f) => [f.field_id, f.value]),
      ) as Partial<Record<WorkIntakeSixClearFieldId, string>>;
      return {
        ...state,
        ...fromIntake(detail.intake),
        mode,
        chain,
        modeDirty: mode !== detail.intake.workplace_mode || chain !== detail.intake.workplace_chain,
        title: keepStory ? state.title : detail.intake.title,
        // `pii_attested` là sự thật của server (D31: thêm tệp ⇒ server xoá) — kể cả khi lời kể đang có sửa chưa lưu,
        // để lần PUT sau không gửi lại một xác nhận cũ thay người gửi.
        story: keepStory ? { ...state.story, pii_attested: detail.story.pii_attested ?? false } : normalizeStory(detail.story, mode),
        attachments: detail.attachments,
        questions: detail.askback.questions,
        questionsStale: detail.askback.questions_stale || (keepStory && detail.askback.questions.length > 0),
        answers: keepAnswers ? state.answers : answersById(detail.askback.answers),
        missingFiles: keepAnswers ? state.missingFiles : { ...(detail.askback.missing_file_notes ?? {}) },
        sixRo: detail.six_ro,
        sixClearEdits: keepSix ? state.sixClearEdits : serverEdits,
        duplicateCheck: detail.duplicate_check,
        duplicateAck: detail.duplicate_ack,
      };
    }

    case "SET_MODE":
      if (action.mode === state.mode && (action.chain ?? null) === state.chain) return state;
      return editStory(state, {
        ...resetBody(state), mode: action.mode, chain: action.chain ?? null, modeDirty: state.intakeId !== null, title: "", exampleId: null,
        story: emptyStory(action.mode),
      });

    case "LOAD_EXAMPLE":
      return editStory(state, {
        ...resetBody(state), exampleId: action.exampleId, title: action.title, story: normalizeStory(action.story, state.mode),
      });

    case "CLEAR":
      return editStory(state, { ...resetBody(state), exampleId: null, title: "", story: emptyStory(state.mode) });

    case "SET_TITLE":
      return editStory(state, { title: action.title });

    case "PATCH_STORY":
      return editStory(state, { story: { ...state.story, ...action.patch } });

    case "ADD_STEP":
      if (state.story.steps.some((s) => s.key === action.key)) return state;
      return editStory(state, { story: { ...state.story, steps: [...state.story.steps, emptyStep(action.key)] } });

    case "REMOVE_STEP":
      // Bỏ bước chỉ khi còn ≥2 (P:413); bỏ ⇒ xoá mọi đánh dấu thiếu tệp (`msk={}`, P:463).
      if (state.story.steps.length < 2 || !state.story.steps.some((s) => s.key === action.key)) return state;
      return {
        ...editStory(state, { story: { ...state.story, steps: state.story.steps.filter((s) => s.key !== action.key) } }),
        missingFiles: {},
        edits: { ...bump(state, "story"), answers: state.edits.answers + (Object.keys(state.missingFiles).length ? 1 : 0) },
      };

    case "PATCH_STEP":
      return mapStep(state, action.key, (s) => ({ ...s, ...action.patch }));

    case "SET_ACTION":
      return mapStep(state, action.key, (s) => ({ ...s, actions: s.actions.map((a, i) => (i === action.index ? action.text : a)) }));

    case "INSERT_ACTION":
      // Enter chèn thao tác trống NGAY SAU ô hiện tại (P:465).
      return mapStep(state, action.key, (s) => {
        const actions = [...s.actions];
        actions.splice(action.after + 1, 0, "");
        return { ...s, actions };
      });

    case "REMOVE_ACTION": {
      const step = state.story.steps.find((s) => s.key === action.key);
      if (!step || step.actions.length < 2) return state; // nút × chỉ khi ≥2 (P:409)
      return mapStep(state, action.key, (s) => ({ ...s, actions: s.actions.filter((_, i) => i !== action.index) }));
    }

    case "CREATED":
      // Chuỗi chưa chọn lúc tạo (server lấy chuỗi duy nhất / chip đầu) ⇒ nhận chuỗi server đã lưu.
      return {
        ...state, ...fromIntake(action.intake), modeDirty: false,
        chain: state.chain === null && state.mode === action.intake.workplace_mode ? action.intake.workplace_chain : state.chain,
      };

    case "FILES_ADDED":
      // D31: server xoá `pii_attested` khi nhận tệp mới (xác nhận cũ không phủ tệp mới) ⇒ state nhận đúng hệ quả đó
      // của lần ghi (như tệp được thêm), không đếm là sửa của người gửi; lần gửi sau hỏi lại hộp xác nhận.
      // D34: thêm / gỡ tệp tăng `revision` ⇒ nhận revision server trả (luật 8), lần lưu sau không 409 vô cớ.
      return {
        ...state, revision: action.revision,
        attachments: [...state.attachments, ...action.attachments], story: { ...state.story, pii_attested: false },
      };

    case "FILE_REMOVED":
      return {
        ...state, revision: action.revision,
        attachments: state.attachments.filter((a) => a.attachment_id !== action.attachmentId),
      };

    case "ASKED":
      return {
        ...state,
        ...fromIntake(action.result.intake),
        questions: action.result.askback.questions,
        questionsStale: action.result.askback.questions_stale,
        answers: isDirty(state, "answers") ? state.answers : answersById(action.result.askback.answers),
        duplicateCheck: action.result.duplicate_check,
      };

    case "ANSWER": {
      const q = state.questions.find((x) => x.question_id === action.questionId);
      const keepOther = q !== undefined && openOption(q) === action.choice;
      return editAnswer(state, action.questionId, {
        question_id: action.questionId, choice: action.choice,
        other_text: keepOther ? (state.answers[action.questionId]?.other_text ?? null) : null,
      });
    }

    case "OTHER_TEXT":
      return editAnswer(state, action.questionId, {
        question_id: action.questionId, choice: state.answers[action.questionId]?.choice ?? null, other_text: action.text,
      });

    case "TOGGLE_MISSING": {
      const missingFiles = { ...state.missingFiles };
      if (action.stepKey in missingFiles) delete missingFiles[action.stepKey];
      else missingFiles[action.stepKey] = "";
      return { ...state, missingFiles, edits: bump(state, "answers") };
    }

    case "MISSING_NOTE":
      if (!(action.stepKey in state.missingFiles)) return state;
      return { ...state, missingFiles: { ...state.missingFiles, [action.stepKey]: action.text }, edits: bump(state, "answers") };

    case "EDIT_SIX_CLEAR":
      return { ...state, sixClearEdits: { ...state.sixClearEdits, [action.field]: action.value }, edits: bump(state, "sixClear") };

    case "DUPLICATE_CHECKED":
      return { ...state, duplicateCheck: action.check };

    case "DUPLICATE_ACKED":
      return { ...state, ...fromIntake(action.intake), duplicateAck: action.ack };

    case "SAVED": {
      const next: WorkIntakeDraftState = {
        ...state,
        ...(action.intake ? fromIntake(action.intake) : {}),
        saved: { ...state.saved, [action.part]: Math.max(state.saved[action.part], action.upTo) },
        saveError: null,
      };
      if (action.part === "story" && action.upTo >= state.edits.story) next.modeDirty = false;
      if (action.revision !== undefined) next.revision = action.revision;
      if (action.sixRo) next.sixRo = action.sixRo;
      return next;
    }

    case "SAVE_FAILED":
      return { ...state, saveError: action.message };
  }
}

/** Phiếu 6 RÕ đang hiện: phiếu server + ô đang sửa tay (ô sửa tay ⇒ `override`). `null` khi chưa có phiếu. */
export function displayedSixRo(state: WorkIntakeDraftState): WorkIntakeSixClear | null {
  if (!state.sixRo) return null;
  return {
    fields: state.sixRo.fields.map((f) => {
      const edit = state.sixClearEdits[f.field_id];
      return edit === undefined || (f.state === "override" && f.value === edit) ? f : { ...f, value: edit, state: "override" };
    }),
  };
}
