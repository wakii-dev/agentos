/**
 * Chữ của `teachLessonModel.ts` (bài dạy thầy–trò) — message descriptor, dịch lúc đọc qua
 * `t()` (spec ui-i18n-en T-8). Tách file riêng để mô hình không vượt ngân sách kích thước.
 *
 * `copyTable` giữ hình `Record<khoá, string>` cho các bảng đã export (component ở nơi khác
 * vẫn đọc `BANG[khoá]` như chuỗi): mỗi lần đọc một khoá là một lần `t()` ⇒ đổi ngôn ngữ là
 * đổi ngay, không đông cứng chữ lúc nạp module.
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

export function copyTable<K extends string>(messages: Record<K, MessageDescriptor>): Readonly<Record<K, string>> {
  const table = {} as Record<K, string>;
  for (const key of Object.keys(messages) as K[]) {
    Object.defineProperty(table, key, { enumerable: true, get: () => t(messages[key]) });
  }
  return Object.freeze(table);
}

export const PHASE_MSG = defineMessages({
  plan: { id: "teach.lesson-model.phase.plan", defaultMessage: "Đang hiểu cả quy trình", description: "Giai đoạn bài dạy: hiểu toàn bộ quy trình" },
  skills: { id: "teach.lesson-model.phase.skills", defaultMessage: "Dạy từng bước", description: "Giai đoạn bài dạy: dạy từng bước" },
  wiring: { id: "teach.lesson-model.phase.wiring", defaultMessage: "Nối các bước", description: "Giai đoạn bài dạy: nối các bước" },
  exam: { id: "teach.lesson-model.phase.exam", defaultMessage: "Bài thi cuối", description: "Giai đoạn bài dạy: bài thi cuối" },
  ready: { id: "teach.lesson-model.phase.ready", defaultMessage: "Đã đạt bài thi — sẵn sàng kích hoạt", description: "Giai đoạn bài dạy: đã đạt bài thi" },
});

export const SKILL_STATE_MSG = defineMessages({
  proposed: { id: "teach.lesson-model.skill-state.proposed", defaultMessage: "Đề xuất", description: "Trạng thái kỹ năng trong bài dạy: mới đề xuất" },
  testing: { id: "teach.lesson-model.skill-state.testing", defaultMessage: "Đang kiểm tra", description: "Trạng thái kỹ năng: đang kiểm tra" },
  locked: { id: "teach.lesson-model.skill-state.locked", defaultMessage: "Đã khoá", description: "Trạng thái kỹ năng: đã khoá (người dạy xác nhận)" },
});

export const STALE_REASON_MSG = defineMessages({
  unlocked: { id: "teach.lesson-model.stale.unlocked", defaultMessage: "Đã mở khoá để sửa — cần kiểm tra và khoá lại.", description: "Lý do kỹ năng cần kiểm tra lại: vừa mở khoá" },
  upstream_changed: { id: "teach.lesson-model.stale.upstream-changed", defaultMessage: "Bước phía trước vừa đổi nên dữ liệu vào bước này đổi — cần kiểm tra lại.", description: "Lý do kiểm tra lại: bước trước đổi" },
  wiring_changed: { id: "teach.lesson-model.stale.wiring-changed", defaultMessage: "Cách nối vào bước này vừa đổi — cần kiểm tra lại.", description: "Lý do kiểm tra lại: cách nối đổi" },
});

export const ROW_OUTCOME_MSG = defineMessages({
  kept: { id: "teach.lesson-model.row.kept", defaultMessage: "Giữ", description: "Kết quả một dòng mẫu: giữ lại" },
  dropped: { id: "teach.lesson-model.row.dropped", defaultMessage: "Loại", description: "Kết quả một dòng mẫu: bị loại" },
  changed: { id: "teach.lesson-model.row.changed", defaultMessage: "Đổi", description: "Kết quả một dòng mẫu: bị đổi" },
  added: { id: "teach.lesson-model.row.added", defaultMessage: "Thêm", description: "Kết quả một dòng mẫu: được thêm" },
  match: { id: "teach.lesson-model.row.match", defaultMessage: "Khớp", description: "Kết quả đối soát một dòng: khớp" },
  mismatch: { id: "teach.lesson-model.row.mismatch", defaultMessage: "Lệch", description: "Kết quả đối soát một dòng: lệch" },
  missing_left: { id: "teach.lesson-model.row.missing-left", defaultMessage: "Thiếu bên trái", description: "Kết quả đối soát: thiếu ở bảng trái" },
  missing_right: { id: "teach.lesson-model.row.missing-right", defaultMessage: "Thiếu bên phải", description: "Kết quả đối soát: thiếu ở bảng phải" },
});

export const TEST_RESULT_MSG = defineMessages({
  pass: { id: "teach.lesson-model.test.pass", defaultMessage: "Chạy đúng trên dòng mẫu — anh/chị xem bảng, đúng ý thì bấm “Đúng rồi”.", description: "Kết quả kiểm tra kỹ năng trên dòng mẫu: đạt" },
  fail: { id: "teach.lesson-model.test.fail", defaultMessage: "Chạy trên dòng mẫu bị lỗi — anh/chị nói lại cách làm bước này trong hội thoại.", description: "Kết quả kiểm tra: lỗi" },
  no_rows: { id: "teach.lesson-model.test.no-rows", defaultMessage: "Chưa kiểm được: file mẫu không có dòng nào tới bước này. Thêm dòng mẫu rồi chạy lại.", description: "Kết quả kiểm tra: không có dòng mẫu" },
  pending: { id: "teach.lesson-model.test.pending", defaultMessage: "Bước này còn câu hỏi chưa trả lời nên chưa chạy được — trả lời trong hội thoại.", description: "Kết quả kiểm tra: còn câu hỏi treo" },
  no_effect: { id: "teach.lesson-model.test.no-effect", defaultMessage: "Trên dòng mẫu, bước này không đổi dòng nào. Nếu mẫu đúng là không có dòng bị ảnh hưởng, bấm xác nhận; tốt hơn là thêm dòng chạm điều kiện.", description: "Kết quả kiểm tra: bước không tác động dòng nào" },
  explain_mismatch: { id: "teach.lesson-model.test.explain-mismatch", defaultMessage: "Em chưa giải thích được từng dòng khớp với kết quả chạy thật, nên chưa hiện lý do và chưa khoá được. Anh/chị nói lại quy tắc của bước này nhé.", description: "Kết quả kiểm tra: lời giải thích không khớp kết quả thật" },
});

export const SKILL_KIND_MSG = defineMessages({
  source: { id: "teach.lesson-model.kind.source", defaultMessage: "Nhận dữ liệu", description: "Loại bước trong bài dạy: nhận dữ liệu" },
  clean: { id: "teach.lesson-model.kind.clean", defaultMessage: "Làm sạch / lọc", description: "Loại bước: làm sạch / lọc" },
  merge_concat: { id: "teach.lesson-model.kind.merge-concat", defaultMessage: "Gộp bảng", description: "Loại bước: gộp bảng (nối dọc)" },
  join: { id: "teach.lesson-model.kind.join", defaultMessage: "Ghép bảng", description: "Loại bước: ghép bảng theo khoá" },
  aggregate: { id: "teach.lesson-model.kind.aggregate", defaultMessage: "Tổng hợp", description: "Loại bước: tổng hợp" },
  reconcile: { id: "teach.lesson-model.kind.reconcile", defaultMessage: "Đối soát", description: "Loại bước: đối soát" },
  output: { id: "teach.lesson-model.kind.output", defaultMessage: "Kết quả", description: "Loại bước: kết quả cuối" },
  notification: { id: "teach.lesson-model.kind.notification", defaultMessage: "Thông báo", description: "Loại bước: thông báo" },
});

export const WIRING_SOURCE_MSG = defineMessages({
  grammar: { id: "teach.lesson-model.wiring.grammar", defaultMessage: "Theo câu anh/chị nói", description: "Nguồn của đề xuất nối bước: theo câu người dạy" },
  llm: { id: "teach.lesson-model.wiring.llm", defaultMessage: "Em đoán từ câu anh/chị nói — cần anh/chị xác nhận", description: "Nguồn đề xuất nối bước: đoán, cần xác nhận" },
  tim: { id: "teach.lesson-model.wiring.tim", defaultMessage: "Tím đề xuất từ các bước hiện có", description: "Nguồn đề xuất nối bước: Tím (tên trợ giúp) đề xuất" },
});

export const EXAM_VERDICT_MSG = defineMessages({
  pass: { id: "teach.lesson-model.exam.pass", defaultMessage: "Đạt: kết quả khớp 100 % với kết quả mong muốn.", description: "Kết quả bài thi: đạt" },
  fail: { id: "teach.lesson-model.exam.fail", defaultMessage: "Chưa đạt: kết quả còn lệch với kết quả mong muốn.", description: "Kết quả bài thi: chưa đạt" },
  key_error: { id: "teach.lesson-model.exam.key-error", defaultMessage: "Chưa so được: cần biết cột nào xác định một dòng.", description: "Kết quả bài thi: thiếu cột khoá" },
});

export const LESSON_ERROR_MSG = defineMessages({
  SKILL_TEST_STALE: { id: "teach.lesson-model.error.skill-test-stale", defaultMessage: "Bước này vừa đổi sau lần kiểm tra — em chạy kiểm tra lại rồi anh/chị khoá nhé.", description: "Lỗi bài dạy: bước đổi sau lần kiểm tra" },
  SKILL_LOCKED: { id: "teach.lesson-model.error.skill-locked", defaultMessage: "Bước này đã khoá — mở khoá trước rồi mới sửa được.", description: "Lỗi bài dạy: bước đã khoá" },
  LOCKED_ELEMENT_TOUCHED: { id: "teach.lesson-model.error.locked-element-touched", defaultMessage: "Thay đổi vừa rồi chạm vào một bước đã khoá nên em không áp — mở khoá bước đó trước.", description: "Lỗi bài dạy: thay đổi chạm bước đã khoá" },
  SKILL_NOT_LOCKABLE: { id: "teach.lesson-model.error.skill-not-lockable", defaultMessage: "Chưa khoá được: bài kiểm tra mới nhất chưa đạt hoặc bước còn câu hỏi.", description: "Lỗi bài dạy: chưa khoá được" },
  IR_UNGROUNDED: { id: "teach.lesson-model.error.ir-ungrounded", defaultMessage: "Còn giá trị em chưa thấy anh/chị nói hay có trong file mẫu — xác nhận các câu hỏi trước khi thi.", description: "Lỗi bài dạy: còn giá trị chưa có căn cứ" },
  CONTEXT_BUDGET_EXCEEDED: { id: "teach.lesson-model.error.context-budget-exceeded", defaultMessage: "Bước này quá dài để em xử lý một lần — anh/chị tách nó thành hai bước nhé.", description: "Lỗi bài dạy: bước quá dài" },
  EXAM_DAG_NOT_RUNNABLE: { id: "teach.lesson-model.error.exam-dag-not-runnable", defaultMessage: "Quy trình còn bước chưa chạy được nên chưa thi được.", description: "Lỗi bài thi: còn bước chưa chạy được" },
  EXAM_OUTPUT_AMBIGUOUS: { id: "teach.lesson-model.error.exam-output-ambiguous", defaultMessage: "Chưa rõ bước nào cho kết quả cuối — nối các bước tới một kết quả trước khi thi.", description: "Lỗi bài thi: không rõ bước kết quả cuối" },
  EXAM_REQUIRED: { id: "teach.lesson-model.error.exam-required", defaultMessage: "Cần làm lại bài thi trên bản hiện tại trước khi kích hoạt.", description: "Lỗi kích hoạt: cần thi lại" },
  DRAFT_VERSION_STALE: { id: "teach.lesson-model.error.draft-version-stale", defaultMessage: "Bài dạy vừa được cập nhật ở nơi khác — em đã nạp lại.", description: "Lỗi bài dạy: phiên bản cũ, đã nạp lại" },
});

export const LESSON_CELL_MSG = defineMessages({
  yes: { id: "teach.lesson-model.cell.yes", defaultMessage: "Có", description: "Giá trị ô kiểu đúng/sai: đúng" },
  no: { id: "teach.lesson-model.cell.no", defaultMessage: "Không", description: "Giá trị ô kiểu đúng/sai: sai" },
});
