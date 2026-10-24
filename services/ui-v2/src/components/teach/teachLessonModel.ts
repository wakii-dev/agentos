/**
 * Bài dạy theo vòng thầy–trò — mô hình hiển thị **thuần** (spec `teach-compose-v2` R-17…R-23,
 * R-26, R-33; D-22 · D-26 · D-35). Chủ sở hữu DUY NHẤT của chữ tiếng Việt cho trạng thái kỹ năng,
 * kết quả từng dòng, kết quả bài kiểm tra/bài thi và mã lỗi của các cửa bài dạy.
 *
 * Luật:
 *   • Không suy diễn nghiệp vụ ở FE: lời giải thích, lý do từng dòng, câu đọc lại nối dây và kết
 *     quả kiểm đều là chữ server sinh tất định (verbalize/explain_copy/wiring_checks). Ở đây chỉ
 *     gắn nhãn cho VỐN TỪ ĐÓNG của hợp đồng + quyết định nút nào bấm được.
 *   • Không có trình sửa thao tác/tham số (INV-2, ADR no-opchain): lời sửa đi qua hội thoại; nút
 *     chỉ là Chạy kiểm tra · Đúng rồi/Khoá · Mở khoá · Sửa bằng lời (đưa con trỏ về ô chat).
 *   • Đồ thị dựng từ CẠNH IR (đầu vào của từng kỹ năng trong lời giải thích, hoặc cạnh của đề xuất
 *     nối dây); bố cục tầng tính tất định ở đây, không thư viện.
 */
import type {
  TeachExamResult, TeachLoopView, TeachRowOutcome, TeachSkillState, TeachSkillStaleReason,
  TeachSkillTestResult, TeachSkillView, TeachWiringProposal, TeachWiringSource,
} from "@/lib/teachLessonApi";

// ── Nhãn cho vốn từ đóng (khoá = enum của hợp đồng; test so với client TS sinh ra) ──────

export const PHASE_COPY: Record<TeachLoopView["phase"], string> = {
  plan: "Đang hiểu cả quy trình",
  skills: "Dạy từng bước",
  wiring: "Nối các bước",
  exam: "Bài thi cuối",
  ready: "Đã đạt bài thi — sẵn sàng kích hoạt",
};

export const SKILL_STATE_COPY: Record<TeachSkillState, string> = {
  proposed: "Đề xuất",
  testing: "Đang kiểm tra",
  locked: "Đã khoá",
};

export const SKILL_STATE_TONE: Record<TeachSkillState, string> = {
  proposed: "bg-line-soft text-muted",
  testing: "bg-status-info-bg text-status-info",
  locked: "bg-status-ok-bg text-status-ok",
};

export const STALE_REASON_COPY: Record<TeachSkillStaleReason, string> = {
  unlocked: "Đã mở khoá để sửa — cần kiểm tra và khoá lại.",
  upstream_changed: "Bước phía trước vừa đổi nên dữ liệu vào bước này đổi — cần kiểm tra lại.",
  wiring_changed: "Cách nối vào bước này vừa đổi — cần kiểm tra lại.",
};

export const ROW_OUTCOME_COPY: Record<TeachRowOutcome, string> = {
  kept: "Giữ",
  dropped: "Loại",
  changed: "Đổi",
  added: "Thêm",
  match: "Khớp",
  mismatch: "Lệch",
  missing_left: "Thiếu bên trái",
  missing_right: "Thiếu bên phải",
};

export const ROW_OUTCOME_TONE: Record<TeachRowOutcome, string> = {
  kept: "text-status-ok", dropped: "text-status-err", changed: "text-status-info", added: "text-status-info",
  match: "text-status-ok", mismatch: "text-status-err", missing_left: "text-status-warn", missing_right: "text-status-warn",
};

export const TEST_RESULT_COPY: Record<TeachSkillTestResult, string> = {
  pass: "Chạy đúng trên dòng mẫu — anh/chị xem bảng, đúng ý thì bấm “Đúng rồi”.",
  fail: "Chạy trên dòng mẫu bị lỗi — anh/chị nói lại cách làm bước này trong hội thoại.",
  no_rows: "Chưa kiểm được: file mẫu không có dòng nào tới bước này. Thêm dòng mẫu rồi chạy lại.",
  pending: "Bước này còn câu hỏi chưa trả lời nên chưa chạy được — trả lời trong hội thoại.",
  no_effect: "Trên dòng mẫu, bước này không đổi dòng nào. Nếu mẫu đúng là không có dòng bị ảnh hưởng, bấm xác nhận; tốt hơn là thêm dòng chạm điều kiện.",
  explain_mismatch: "Em chưa giải thích được từng dòng khớp với kết quả chạy thật, nên chưa hiện lý do và chưa khoá được. Anh/chị nói lại quy tắc của bước này nhé.",
};

export const TEST_RESULT_TONE: Record<TeachSkillTestResult, string> = {
  pass: "text-status-ok", fail: "text-status-err", no_rows: "text-status-warn",
  pending: "text-status-warn", no_effect: "text-status-warn", explain_mismatch: "text-status-err",
};

export const SKILL_KIND_COPY: Record<TeachSkillView["kind"], string> = {
  source: "Nhận dữ liệu", clean: "Làm sạch / lọc", merge_concat: "Gộp bảng", join: "Ghép bảng",
  aggregate: "Tổng hợp", reconcile: "Đối soát", output: "Kết quả", notification: "Thông báo",
};

export const WIRING_SOURCE_COPY: Record<TeachWiringSource, string> = {
  grammar: "Theo câu anh/chị nói",
  llm: "Em đoán từ câu anh/chị nói — cần anh/chị xác nhận",
  tim: "Tím đề xuất từ các bước hiện có",
};

export const EXAM_VERDICT_COPY: Record<TeachExamResult["result"], string> = {
  pass: "Đạt: kết quả khớp 100 % với kết quả mong muốn.",
  fail: "Chưa đạt: kết quả còn lệch với kết quả mong muốn.",
  key_error: "Chưa so được: cần biết cột nào xác định một dòng.",
};

/** Mã lỗi của các cửa bài dạy (D-29 · D-33…D-35, T-22 ánh xạ) → câu cho người dạy. */
export const LESSON_ERROR_COPY: Record<string, string> = {
  SKILL_TEST_STALE: "Bước này vừa đổi sau lần kiểm tra — em chạy kiểm tra lại rồi anh/chị khoá nhé.",
  SKILL_LOCKED: "Bước này đã khoá — mở khoá trước rồi mới sửa được.",
  LOCKED_ELEMENT_TOUCHED: "Thay đổi vừa rồi chạm vào một bước đã khoá nên em không áp — mở khoá bước đó trước.",
  SKILL_NOT_LOCKABLE: "Chưa khoá được: bài kiểm tra mới nhất chưa đạt hoặc bước còn câu hỏi.",
  IR_UNGROUNDED: "Còn giá trị em chưa thấy anh/chị nói hay có trong file mẫu — xác nhận các câu hỏi trước khi thi.",
  CONTEXT_BUDGET_EXCEEDED: "Bước này quá dài để em xử lý một lần — anh/chị tách nó thành hai bước nhé.",
  EXAM_DAG_NOT_RUNNABLE: "Quy trình còn bước chưa chạy được nên chưa thi được.",
  EXAM_OUTPUT_AMBIGUOUS: "Chưa rõ bước nào cho kết quả cuối — nối các bước tới một kết quả trước khi thi.",
  EXAM_REQUIRED: "Cần làm lại bài thi trên bản hiện tại trước khi kích hoạt.",
  DRAFT_VERSION_STALE: "Bài dạy vừa được cập nhật ở nơi khác — em đã nạp lại.",
};

export function lessonErrorCopy(code: string | null): string | null {
  return code ? LESSON_ERROR_COPY[code] ?? null : null;
}

// ── Kỹ năng ──────────────────────────────────────────────────────────────────────────────

export function skillById(view: TeachLoopView | null, elementId: string | null): TeachSkillView | undefined {
  return elementId ? view?.skills.find((skill) => skill.element_id === elementId) : undefined;
}

export function skillByLetter(view: TeachLoopView | null, letter: string): TeachSkillView | undefined {
  return view?.skills.find((skill) => skill.letter === letter);
}

/** Kỹ năng đang hiện: cái người dạy chọn, không thì con trỏ, không thì kỹ năng đầu. */
export function shownSkill(view: TeachLoopView | null, selected: string | null): TeachSkillView | undefined {
  return skillById(view, selected) ?? skillById(view, view?.cursor ?? null) ?? view?.skills[0];
}

export function skillLabel(skill: TeachSkillView): string {
  return `${skill.letter} · ${skill.name}`;
}

/**
 * Khoá được khi (R-20): chưa khoá, có bài kiểm tra mới nhất `pass` (hoặc `no_effect` — chính cú
 * bấm là xác nhận "mẫu không có dòng nào bị ảnh hưởng"), và không còn câu hỏi treo. Server vẫn
 * là cổng thật (digest, pending): FE chỉ không mời bấm khi chắc chắn bị từ chối.
 */
export function lockKind(skill: TeachSkillView): "lock" | "confirm_no_effect" | null {
  if (skill.state === "locked" || !skill.test || skill.open_questions.length > 0) return null;
  if (skill.test.result === "pass") return "lock";
  if (skill.test.result === "no_effect") return "confirm_no_effect";
  return null;
}

/** Con trỏ đang ở một kỹ năng đã khoá ⇒ mời sang kỹ năng kế (server tiến con trỏ, D-22). */
export function canAdvance(view: TeachLoopView | null): boolean {
  if (!view) return false;
  if (view.phase === "plan") return true;
  return view.phase === "skills" && skillById(view, view.cursor)?.state === "locked";
}

export function allLocked(view: TeachLoopView | null): boolean {
  return Boolean(view && view.skills.length > 0 && view.skills.every((skill) => skill.state === "locked"));
}

// ── Đồ thị (cạnh IR → tầng) ──────────────────────────────────────────────────────────────

export type GraphEdge = [string, string];

/** Cạnh IR hiện có: mỗi đầu vào (chữ cái) trong lời giải thích → kỹ năng. */
export function irEdges(view: TeachLoopView | null): GraphEdge[] {
  const letters = new Set((view?.skills ?? []).map((skill) => skill.letter));
  const edges: GraphEdge[] = [];
  for (const skill of view?.skills ?? []) {
    for (const input of skill.explanation.inputs) {
      if (letters.has(input.letter)) edges.push([input.letter, skill.letter]);
    }
  }
  return edges;
}

export interface GraphNodeLayout {
  letter: string;
  layer: number;
  index: number;
}

/**
 * Bố cục tầng tất định: tầng = đường dài nhất từ nguồn (cạnh tạo chu trình bị bỏ khi xếp — kiểm
 * chu trình là việc của server, R-22); trong một tầng giữ thứ tự đề xuất (topo) của LoopView.
 */
export function layoutGraph(letters: string[], edges: GraphEdge[]): GraphNodeLayout[] {
  const known = new Set(letters);
  const parents = new Map<string, string[]>(letters.map((letter) => [letter, []]));
  for (const [from, to] of edges) {
    if (known.has(from) && known.has(to) && from !== to) parents.get(to)!.push(from);
  }
  const layer = new Map<string, number>();
  const visiting = new Set<string>();
  const depth = (letter: string): number => {
    const done = layer.get(letter);
    if (done !== undefined) return done;
    if (visiting.has(letter)) return 0;
    visiting.add(letter);
    const value = Math.max(-1, ...parents.get(letter)!.map(depth)) + 1;
    visiting.delete(letter);
    layer.set(letter, value);
    return value;
  };
  const counts = new Map<number, number>();
  return letters.map((letter) => {
    const value = depth(letter);
    const index = counts.get(value) ?? 0;
    counts.set(value, index + 1);
    return { letter, layer: value, index };
  });
}

// ── Nối dây ──────────────────────────────────────────────────────────────────────────────

/**
 * Kỹ năng ĐÃ KHOÁ mà đề xuất đổi đầu vào ⇒ xác nhận sẽ mở khoá chúng (D-35: unlock + set_inputs).
 * So tập đầu vào theo đề xuất với tập đầu vào hiện có (lời giải thích); khác ⇒ sẽ mở khoá.
 */
export function wiringUnlocks(view: TeachLoopView | null, proposal: TeachWiringProposal | undefined): string[] {
  if (!view || !proposal) return [];
  const inputsOf = (edges: GraphEdge[], letter: string) =>
    edges.filter(([, to]) => to === letter).map(([from]) => from).sort().join(",");
  const current = irEdges(view);
  return view.skills
    .filter((skill) => skill.state === "locked")
    .filter((skill) => inputsOf(proposal.edges, skill.letter) !== inputsOf(current, skill.letter))
    .map((skill) => skill.letter);
}

export function wiringConfirmable(proposal: TeachWiringProposal | undefined): boolean {
  return Boolean(proposal && !proposal.confirmed && proposal.checks.every((check) => check.ok));
}

// ── Định tuyến chủ đề (D-36) ────────────────────────────────────────────────────────────

/** Câu gửi vào hội thoại khi người dạy chọn bước bằng nút — tham chiếu tất định bằng chữ cái. */
export function routeReplyText(skill: TeachSkillView): string {
  return `Bước ${skill.letter}`;
}

// ── Hiển thị ô / số ─────────────────────────────────────────────────────────────────────

export function cellText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return value.toLocaleString("vi-VN");
  if (typeof value === "boolean") return value ? "Có" : "Không";
  if (Array.isArray(value)) return value.map(cellText).join(", ");
  return String(value);
}

export function rowKeyText(key: Record<string, unknown>): string {
  return Object.entries(key).map(([column, value]) => `${column} = ${cellText(value)}`).join(" · ");
}

export function matchPctText(exam: TeachExamResult): string {
  return exam.match_pct === null ? "—" : `${exam.match_pct.toLocaleString("vi-VN", { maximumFractionDigits: 1 })} %`;
}

/** Cột khoá người dạy gõ (phân cách bằng dấu phẩy/chấm phẩy/xuống dòng), bỏ rỗng + trùng. */
export function parseKeyColumns(raw: string): string[] {
  return [...new Set(raw.split(/[,;\n]/).map((part) => part.trim()).filter((part) => part !== ""))];
}
