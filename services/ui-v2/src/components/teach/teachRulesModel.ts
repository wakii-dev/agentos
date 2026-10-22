/**
 * Quy tắc xử lý file đọc bằng lời (spec `tax-reconciliation-onboarding` R-10) — chiếu
 * **thuần** các thao tác của bản nháp (`skill_spec.operations[]`) sang câu tiếng Việt.
 *
 * CHỈ ĐỌC. `ui-v2` cố ý không có bề mặt sửa chuỗi thao tác (ADR
 * `docs/adr/adr-v2-experience-layer-no-opchain-surface.html`, rules §3.5); quy tắc
 * được sửa bằng hội thoại (công cụ `edit_skill_operations` đi qua cổng kiểm đặc tả) —
 * form sửa từng quy tắc là Open Question cho B (handoff stage 2c).
 *
 * Từ vựng bám `services/runtime/specs/schemas/operation_kinds.schema.json`; thao tác
 * hay khoá lạ thì nói "chưa diễn đạt được" — KHÔNG bịa nghĩa (rules §0 không
 * silent-wrong). Không có gì riêng cho một nghiệp vụ cụ thể.
 */
import type { TeachDraft, TeachSpecOperation } from "@/lib/teachApi";

/** Loại thao tác là "quy tắc xử lý" (không phải lấy dữ liệu / báo cáo). */
export const RULE_KINDS: ReadonlySet<string> = new Set([
  "transform", "merge", "reconcile", "aggregate", "derive_column", "detect",
]);

type Params = Record<string, unknown>;

function list(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)).filter((item) => item !== "") : [];
}

function cols(value: unknown): string {
  const names = list(value);
  return names.length > 0 ? names.map((name) => `“${name}”`).join(", ") : "(chưa chọn cột)";
}

function expr(value: unknown): string {
  return String(value ?? "").replace(/^expr:\s*/, "").trim() || "(chưa có điều kiện)";
}

const COMPARATORS: Record<string, string> = {
  "==": "bằng", "!=": "khác", ">": "lớn hơn", ">=": "từ", "<": "nhỏ hơn", "<=": "tới",
  contains: "có chứa", not_contains: "không chứa", startswith: "bắt đầu bằng", in: "thuộc",
};

function conditions(rule: Params): string {
  const items = Array.isArray(rule.conditions) ? (rule.conditions as Params[]) : [];
  if (items.length === 0) return expr(rule.predicate);
  const joiner = rule.match === "any" ? " hoặc " : " và ";
  return items
    .map((c) => `“${String(c.column ?? "")}” ${COMPARATORS[String(c.op)] ?? String(c.op)} ${JSON.stringify(c.value ?? "")}`)
    .join(joiner);
}

const NORMALIZE: Record<string, string> = {
  trim: "bỏ khoảng trắng thừa", upper: "viết hoa", lower: "viết thường",
  strip_leading_zeros: "bỏ số 0 ở đầu", lstrip_zeros: "bỏ số 0 ở đầu", digits_only: "chỉ giữ chữ số",
  strip_apostrophe: "bỏ dấu nháy đơn", alnum: "chỉ giữ chữ và số", date: "đổi về ngày",
};

function normalizeWords(value: unknown): string {
  return list(value).map((op) => NORMALIZE[op] ?? op).join(", ");
}

function transformRule(rule: Params): string {
  switch (rule.type) {
    case "drop_rows": return `Bỏ các dòng khi ${conditions(rule)}.`;
    case "keep_rows": return `Chỉ giữ các dòng khi ${conditions(rule)}.`;
    case "rename": {
      const map = (rule.map ?? {}) as Record<string, unknown>;
      const pairs = Object.entries(map).map(([from, to]) => `“${from}” → “${String(to)}”`);
      return `Đổi tên cột: ${pairs.join(", ") || "(chưa có)"}.`;
    }
    case "cast": return `Đổi kiểu cột “${String(rule.field ?? "")}” sang ${String(rule.to_type ?? "")}.`;
    case "derive": return `Tính cột “${String(rule.field ?? "")}” = ${expr(rule.value)}.`;
    case "fill": return `Điền giá trị trống ở cột “${String(rule.field ?? "")}”.`;
    case "dedupe": return "Bỏ các dòng trùng lặp.";
    case "normalize":
      return `Chuẩn hoá cột “${String(rule.field ?? "")}”: ${normalizeWords(rule.ops)}.`;
    default: return `Quy tắc “${String(rule.type ?? "?")}” — chưa diễn đạt được bằng lời.`;
  }
}

const AGG: Record<string, string> = {
  sum: "tổng", count: "số dòng", mean: "trung bình", min: "nhỏ nhất", max: "lớn nhất",
  nunique: "số giá trị khác nhau", first: "giá trị đầu", last: "giá trị cuối",
};

/** Các câu quy tắc của MỘT thao tác (rỗng nếu không phải thao tác quy tắc). */
export function ruleSentences(op: TeachSpecOperation): string[] {
  const p: Params = op.params ?? {};
  switch (op.kind) {
    case "transform":
      return (Array.isArray(p.rules) ? (p.rules as Params[]) : []).map(transformRule);
    case "merge": {
      const mode = String(p.mode ?? "concat");
      const parts = typeof p.expected_parts === "number" ? `${p.expected_parts} ` : "";
      const head = mode === "join"
        ? `Ghép các bảng theo khoá ${cols(p.join_key ?? p.left_on)}.`
        : `Gộp ${parts}bảng đầu vào thành một bảng.`;
      const out = [head];
      if (list(p.dedupe_key).length > 0) out.push(`Bỏ dòng trùng theo ${cols(p.dedupe_key)}.`);
      if (list(p.key_normalize).length > 0) out.push(`Chuẩn hoá khoá trước khi ghép: ${normalizeWords(p.key_normalize)}.`);
      return out;
    }
    case "reconcile": {
      const out = [`Đối soát hai bảng theo khoá ${cols(p.key)}.`];
      if (list(p.compare_fields).length > 0) {
        const tol = typeof p.tolerance === "number" && p.tolerance > 0 ? ` (lệch tối đa ${p.tolerance})` : "";
        out.push(`So sánh ${cols(p.compare_fields)}${tol}; dòng khác nhau là “lệch”.`);
      }
      if (list(p.key_normalize).length > 0) out.push(`Chuẩn hoá khoá trước khi so: ${normalizeWords(p.key_normalize)}.`);
      out.push("Dòng chỉ có ở một bên được liệt kê riêng.");
      return out;
    }
    case "aggregate": {
      const aggs = Array.isArray(p.aggregations) ? (p.aggregations as Params[]) : [];
      const what = aggs.map((a) => `${AGG[String(a.func)] ?? String(a.func)} “${String(a.field ?? "")}”`).join(", ");
      return [`Cộng gộp theo ${cols(p.group_by)}: ${what || "(chưa chọn)"}.`];
    }
    case "derive_column": {
      const items = (Array.isArray(p.derivations) ? p.derivations : p.rules) as Params[] | undefined;
      return (items ?? []).map((d) => `Tính cột “${String(d.as ?? "")}” = ${expr(d.expr)}.`);
    }
    case "detect": {
      const checks = Array.isArray(p.checks) ? (p.checks as Params[]) : [];
      return checks.map((c) => `Đánh dấu dòng khi ${conditions(c)}${c.reason ? ` — ${String(c.reason)}` : ""}.`);
    }
    default:
      return [];
  }
}

export interface RuleStepView {
  stepId: string;
  name: string;
  sentences: string[];
}

/** Bước có quy tắc xử lý, mỗi bước kèm các câu quy tắc theo đúng thứ tự thao tác. */
export function draftRuleSteps(draft: TeachDraft | null): RuleStepView[] {
  const cards = draft?.team_proposal?.skills ?? [];
  const out: RuleStepView[] = [];
  for (const card of cards) {
    const ops = (card.skill_spec?.operations ?? []).filter((op) => RULE_KINDS.has(op.kind));
    const sentences = ops.flatMap(ruleSentences);
    if (sentences.length > 0) out.push({ stepId: card.id, name: (card.name ?? "").trim(), sentences });
  }
  return out;
}

/** Một quy tắc nói bằng lời mà hệ thống CHƯA biểu diễn được (sau 3 lần hỏi lại, S2-H). */
export interface RuleGapView {
  key: string;
  sentence: string;
  /** Tên bước của quy tắc (thẻ `skill_id`), rỗng nếu không tìm thấy. */
  stepName: string;
}

/**
 * `rule_gaps[]` của phiên (`teach_rule_tool`) — hiện nguyên câu người dạy nói, KHÔNG diễn giải
 * lại (không bịa nghĩa); trạng thái luôn là "chưa biểu diễn được" để người dạy biết bước đó
 * chưa làm quy tắc này.
 */
export function draftRuleGaps(draft: TeachDraft | null): RuleGapView[] {
  const gaps = Array.isArray(draft?.rule_gaps) ? draft.rule_gaps : [];
  const cards = draft?.team_proposal?.skills ?? [];
  return gaps
    .filter((gap) => typeof gap?.sentence === "string" && gap.sentence.trim() !== "")
    .map((gap, index) => {
      const card = cards.find((c) => c.id === gap.skill_id || c.skill_spec?.skill_id === gap.skill_id);
      return {
        key: gap.key || `${gap.skill_id ?? ""}-${index}`,
        sentence: (gap.sentence ?? "").trim(),
        stepName: (card?.name ?? "").trim(),
      };
    });
}
