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
import { t, type MessageDescriptor } from "@/lib/i18n";
import { AGG_MSG, COMPARATOR_MSG, NORMALIZE_MSG, RULE_MSG } from "@/components/teach/teachRulesModel.messages";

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
  return names.length > 0 ? names.map((name) => `“${name}”`).join(", ") : t(RULE_MSG.noColumns);
}

function expr(value: unknown): string {
  return String(value ?? "").replace(/^expr:\s*/, "").trim() || t(RULE_MSG.noCondition);
}

const COMPARATORS: Record<string, MessageDescriptor> = {
  "==": COMPARATOR_MSG.eq, "!=": COMPARATOR_MSG.ne, ">": COMPARATOR_MSG.gt, ">=": COMPARATOR_MSG.gte,
  "<": COMPARATOR_MSG.lt, "<=": COMPARATOR_MSG.lte, contains: COMPARATOR_MSG.contains,
  not_contains: COMPARATOR_MSG.notContains, startswith: COMPARATOR_MSG.startsWith, in: COMPARATOR_MSG.in,
};

/** Nhãn của một khoá trong bảng; khoá lạ ⇒ nguyên tên (không bịa nghĩa). */
function word(table: Record<string, MessageDescriptor>, key: string): string {
  return Object.prototype.hasOwnProperty.call(table, key) ? t(table[key]) : key;
}

function conditions(rule: Params): string {
  const items = Array.isArray(rule.conditions) ? (rule.conditions as Params[]) : [];
  if (items.length === 0) return expr(rule.predicate);
  const joiner = ` ${t(rule.match === "any" ? RULE_MSG.or : RULE_MSG.and)} `;
  return items
    .map((c) => `“${String(c.column ?? "")}” ${word(COMPARATORS, String(c.op))} ${JSON.stringify(c.value ?? "")}`)
    .join(joiner);
}

const NORMALIZE: Record<string, MessageDescriptor> = {
  trim: NORMALIZE_MSG.trim, upper: NORMALIZE_MSG.upper, lower: NORMALIZE_MSG.lower,
  strip_leading_zeros: NORMALIZE_MSG.leadingZeros, lstrip_zeros: NORMALIZE_MSG.leadingZeros,
  digits_only: NORMALIZE_MSG.digitsOnly, strip_apostrophe: NORMALIZE_MSG.apostrophe,
  alnum: NORMALIZE_MSG.alnum, date: NORMALIZE_MSG.date,
};

function normalizeWords(value: unknown): string {
  return list(value).map((op) => word(NORMALIZE, op)).join(", ");
}

function transformRule(rule: Params): string {
  switch (rule.type) {
    case "drop_rows": return t(RULE_MSG.dropRows, { condition: conditions(rule) });
    case "keep_rows": return t(RULE_MSG.keepRows, { condition: conditions(rule) });
    case "rename": {
      const map = (rule.map ?? {}) as Record<string, unknown>;
      const pairs = Object.entries(map).map(([from, to]) => `“${from}” → “${String(to)}”`);
      return t(RULE_MSG.rename, { pairs: pairs.join(", ") || t(RULE_MSG.renameNone) });
    }
    case "cast": return t(RULE_MSG.cast, { field: String(rule.field ?? ""), type: String(rule.to_type ?? "") });
    case "derive": return t(RULE_MSG.derive, { field: String(rule.field ?? ""), expr: expr(rule.value) });
    case "fill": return t(RULE_MSG.fill, { field: String(rule.field ?? "") });
    case "dedupe": return t(RULE_MSG.dedupe);
    case "normalize":
      return t(RULE_MSG.normalize, { field: String(rule.field ?? ""), ops: normalizeWords(rule.ops) });
    default: return t(RULE_MSG.unknown, { type: String(rule.type ?? "?") });
  }
}

const AGG: Record<string, MessageDescriptor> = AGG_MSG;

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
        ? t(RULE_MSG.mergeJoin, { columns: cols(p.join_key ?? p.left_on) })
        : t(RULE_MSG.mergeConcat, { parts });
      const out = [head];
      if (list(p.dedupe_key).length > 0) out.push(t(RULE_MSG.dedupeKey, { columns: cols(p.dedupe_key) }));
      if (list(p.key_normalize).length > 0) out.push(t(RULE_MSG.mergeNormalize, { ops: normalizeWords(p.key_normalize) }));
      return out;
    }
    case "reconcile": {
      const out = [t(RULE_MSG.reconcile, { columns: cols(p.key) })];
      if (list(p.compare_fields).length > 0) {
        const tol = typeof p.tolerance === "number" && p.tolerance > 0 ? ` ${t(RULE_MSG.tolerance, { tolerance: String(p.tolerance) })}` : "";
        out.push(t(RULE_MSG.compare, { columns: cols(p.compare_fields), tolerance: tol }));
      }
      if (list(p.key_normalize).length > 0) out.push(t(RULE_MSG.reconcileNormalize, { ops: normalizeWords(p.key_normalize) }));
      out.push(t(RULE_MSG.onlyOneSide));
      return out;
    }
    case "aggregate": {
      const aggs = Array.isArray(p.aggregations) ? (p.aggregations as Params[]) : [];
      const what = aggs.map((a) => `${word(AGG, String(a.func))} “${String(a.field ?? "")}”`).join(", ");
      return [t(RULE_MSG.aggregate, { columns: cols(p.group_by), what: what || t(RULE_MSG.noneChosen) })];
    }
    case "derive_column": {
      const items = (Array.isArray(p.derivations) ? p.derivations : p.rules) as Params[] | undefined;
      return (items ?? []).map((d) => t(RULE_MSG.derive, { field: String(d.as ?? ""), expr: expr(d.expr) }));
    }
    case "detect": {
      const checks = Array.isArray(p.checks) ? (p.checks as Params[]) : [];
      return checks.map((c) => t(RULE_MSG.detect, { condition: conditions(c), reason: c.reason ? ` — ${String(c.reason)}` : "" }));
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
