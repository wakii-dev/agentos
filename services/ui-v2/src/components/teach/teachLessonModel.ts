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
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import {
  copyTable, EXAM_VERDICT_MSG, LESSON_CELL_MSG, LESSON_ERROR_MSG, PHASE_MSG, ROW_OUTCOME_MSG,
  SKILL_KIND_MSG, SKILL_STATE_MSG, STALE_REASON_MSG, TEST_RESULT_MSG, WIRING_SOURCE_MSG,
} from "@/components/teach/teachLessonModel.messages";

// ── Nhãn cho vốn từ đóng (khoá = enum của hợp đồng; test so với client TS sinh ra) ──────

export const PHASE_COPY: Readonly<Record<TeachLoopView["phase"], string>> = copyTable(PHASE_MSG);

export const SKILL_STATE_COPY: Readonly<Record<TeachSkillState, string>> = copyTable(SKILL_STATE_MSG);

export const SKILL_STATE_TONE: Record<TeachSkillState, string> = {
  proposed: "bg-line-soft text-muted",
  testing: "bg-status-info-bg text-status-info",
  locked: "bg-status-ok-bg text-status-ok",
};

export const STALE_REASON_COPY: Readonly<Record<TeachSkillStaleReason, string>> = copyTable(STALE_REASON_MSG);

export const ROW_OUTCOME_COPY: Readonly<Record<TeachRowOutcome, string>> = copyTable(ROW_OUTCOME_MSG);

export const ROW_OUTCOME_TONE: Record<TeachRowOutcome, string> = {
  kept: "text-status-ok", dropped: "text-status-err", changed: "text-status-info", added: "text-status-info",
  match: "text-status-ok", mismatch: "text-status-err", missing_left: "text-status-warn", missing_right: "text-status-warn",
};

export const TEST_RESULT_COPY: Readonly<Record<TeachSkillTestResult, string>> = copyTable(TEST_RESULT_MSG);

export const TEST_RESULT_TONE: Record<TeachSkillTestResult, string> = {
  pass: "text-status-ok", fail: "text-status-err", no_rows: "text-status-warn",
  pending: "text-status-warn", no_effect: "text-status-warn", explain_mismatch: "text-status-err",
};

export const SKILL_KIND_COPY: Readonly<Record<TeachSkillView["kind"], string>> = copyTable(SKILL_KIND_MSG);

export const WIRING_SOURCE_COPY: Readonly<Record<TeachWiringSource, string>> = copyTable(WIRING_SOURCE_MSG);

export const EXAM_VERDICT_COPY: Readonly<Record<TeachExamResult["result"], string>> = copyTable(EXAM_VERDICT_MSG);

/** Mã lỗi của các cửa bài dạy (D-29 · D-33…D-35, T-22 ánh xạ) → câu cho người dạy. */
export const LESSON_ERROR_COPY: Readonly<Record<string, string>> = copyTable(LESSON_ERROR_MSG);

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
  return `Bước ${skill.letter}`; // i18n-ignore: câu gửi vào hội thoại, server định tuyến tất định theo "Bước <chữ cái>"
}

// ── Hiển thị ô / số ─────────────────────────────────────────────────────────────────────

export function cellText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return fmtNumber(value);
  if (typeof value === "boolean") return t(value ? LESSON_CELL_MSG.yes : LESSON_CELL_MSG.no);
  if (Array.isArray(value)) return value.map(cellText).join(", ");
  return String(value);
}

export function rowKeyText(key: Record<string, unknown>): string {
  return Object.entries(key).map(([column, value]) => `${column} = ${cellText(value)}`).join(" · ");
}

export function matchPctText(exam: TeachExamResult): string {
  return exam.match_pct === null ? "—" : `${fmtNumber(exam.match_pct, { maximumFractionDigits: 1 })} %`;
}

/** Cột khoá người dạy gõ (phân cách bằng dấu phẩy/chấm phẩy/xuống dòng), bỏ rỗng + trùng. */
export function parseKeyColumns(raw: string): string[] {
  return [...new Set(raw.split(/[,;\n]/).map((part) => part.trim()).filter((part) => part !== ""))];
}
