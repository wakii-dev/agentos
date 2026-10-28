/**
 * Typed API + nhãn tiếng Việt + luật hiển thị thuần của tab "Từ điển" (spec kb-feedback-wave
 * R-8; kb-harness-wave-4 **R-24** ô tìm; kb-doc-faq-lifecycle v2 **R-42…R-47, R-51**, ADR-0098).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route KB không có prefix `/api` ở backend
 * (ingress strip — rules.md §5.6), FE gọi `<BASE=/api>` + `/kb/shorthand`.
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { createContext } from "react";
import { call, qs } from "@/lib/http";
import { faqErrorBody, faqErrorMessage } from "@/lib/kbFaqApi";
import type {
  KbDictionaryImportMode, KbDictionaryImportPlan, KbDictionaryLevel, KbShorthand,
  KbShorthandCreated, KbShorthandKind, KbShorthandListResponse, KbShorthandMineResult,
  KbShorthandStatus, KbSynonymSet, KbSynonymSetCreateInput, KbSynonymSetList,
  KbSynonymSetPutInput, KbSynonymSuggestion, KbSynonymSuggestResult,
} from "@/lib/kbShorthandTypes";

/** v2 — mặc định nhập: không ghi đè mục đang có. */
export const DEFAULT_IMPORT_MODE: KbDictionaryImportMode = "keep";

const setPath = (groupId: number, tail = ""): string =>
  `/kb/shorthand/synonym-sets/${encodeURIComponent(String(groupId))}${tail}`;

export const kbShorthandApi = {
  /**
   * Từ điển mà tenant của người gọi thấy: hàng dùng chung + bản riêng của mình.
   * `?status=proposed` là hàng chờ duyệt, `?kind=synonym` là tab "Đồng nghĩa".
   * `?q=` (R-24) là **ô tìm**: substring không phân biệt hoa/thường trên TỪ
   * nhân viên gõ HOẶC nghĩa đầy đủ (cùng khuôn `faq_store.list_faq` `q`), nên
   * một từ điển dài vẫn tra được "ctv" mà không phải cuộn.
   */
  listShorthand(
    params: {
      status?: KbShorthandStatus; kind?: KbShorthandKind; q?: string; limit?: number;
    } = {},
  ): Promise<KbShorthandListResponse> {
    return call(`/kb/shorthand${qs({ ...params })}`);
  },

  /**
   * Thêm một mục cho TENANT mình. v2 (R-42…R-47): bỏ `status` ⇒ Cấp 1 thành `proposed`,
   * Cấp 2 / Quản trị `active` (Cấp 1 xin `active` ⇒ 403 `DICTIONARY_LEAD_REQUIRED`). Một
   * viết tắt CHỈ một nghĩa: nghĩa thứ hai ⇒ 409 `TERM_EXISTS`; mục dùng chung ⇒ 409
   * `SHARED_ENTRY_READONLY`; `kind=synonym` tạo bộ 2 từ và trả kèm `set`.
   */
  createShorthand(body: {
    term: string; expansion?: string; kind?: KbShorthandKind;
    status?: KbShorthandStatus; note?: string;
  }): Promise<KbShorthandCreated> {
    return call(`/kb/shorthand`, { method: "POST", body });
  },

  /**
   * Quyết định trên một mục: duyệt (`active`), bỏ (`rejected`), sửa nghĩa, hoặc
   * phân loại lại (`kind`). Cấp 2 / Quản trị. Hàng dùng chung ⇒ **409
   * `SHARED_ENTRY_READONLY`** (v2); bỏ nghĩa của mục đang dùng ⇒ 422 `EXPANSION_REQUIRED`.
   */
  patchShorthand(
    rowId: number,
    body: { status?: KbShorthandStatus; expansion?: string; kind?: KbShorthandKind },
  ): Promise<KbShorthand> {
    return call(`/kb/shorthand/${encodeURIComponent(String(rowId))}`, { method: "PATCH", body });
  },

  /**
   * Tìm từ mới từ các câu hỏi chưa trả lời được → ghi thành hàng `proposed` với
   * nghĩa RỖNG để người điền (HITL). An toàn khi chạy lại nhiều lần.
   */
  mineShorthand(body: { limit?: number; lookback?: number } = {}): Promise<KbShorthandMineResult> {
    return call(`/kb/shorthand/mine`, { method: "POST", body });
  },

  // ── v2 (spec kb-doc-faq-lifecycle R-43…R-47, ADR-0098) ────────────────────────

  /**
   * Nhập hàng loạt (Cấp 2 / Quản trị) — `multipart/form-data`. Dòng `từ = nghĩa` (viết tắt)
   * hoặc `a, b, c` (bộ đồng nghĩa). `dryRun` mặc định **true** = xem trước thuần đọc (mỗi
   * dòng `new` / `overwrite` / `skip` / `error` + `reason`); `dryRun=false` ghi `new` +
   * `overwrite` trong MỘT transaction (dòng mới ⇒ Đề xuất), lỗi ⇒ huỷ cả tệp.
   */
  importDictionary(
    file: File, dryRun = true, mode: KbDictionaryImportMode = DEFAULT_IMPORT_MODE,
  ): Promise<KbDictionaryImportPlan> {
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", dryRun ? "true" : "false");
    form.append("mode", mode);
    return call(`/kb/shorthand/import`, { method: "POST", body: form });
  },

  /**
   * Đề xuất BỘ đồng nghĩa từ kho văn bản (Cấp 2 / Quản trị, v2 R-44): mỗi cặp thành bộ
   * mới hoặc thành viên chờ duyệt của MỘT bộ đang dùng; cặp không ghi kèm `reason`.
   */
  suggestSynonymSets(
    body: { document_id?: number; limit?: number } = {},
  ): Promise<KbSynonymSuggestResult> {
    return call(`/kb/shorthand/synonyms/mine`, { method: "POST", body });
  },

  /** Bộ đồng nghĩa (riêng + dùng chung); `q` khớp BẤT KỲ thành viên nào. */
  listSynonymSets(
    params: { status?: KbShorthandStatus; q?: string; limit?: number } = {},
  ): Promise<KbSynonymSetList> {
    return call(`/kb/shorthand/synonym-sets${qs({ ...params })}`);
  },

  getSynonymSet(groupId: number): Promise<KbSynonymSet> {
    return call(setPath(groupId));
  },

  /** Bộ mới 2–10 từ (422 `SYNONYM_SET_SIZE`); từ đã thuộc bộ khác ⇒ 409 `SYNONYM_TERM_TAKEN`. */
  createSynonymSet(input: KbSynonymSetCreateInput): Promise<KbSynonymSet> {
    return call(`/kb/shorthand/synonym-sets`, { method: "POST", body: input });
  },

  /** Sửa bộ (Cấp 2 / Quản trị) — bộ trở thành đúng `terms`. Dùng `group_id` trả về. */
  putSynonymSet(groupId: number, input: KbSynonymSetPutInput): Promise<KbSynonymSet> {
    return call(setPath(groupId), { method: "PUT", body: input });
  },

  /** Duyệt / bỏ / dùng lại CẢ bộ (Cấp 2 / Quản trị); sai trạng thái ⇒ 409 `INVALID_TRANSITION`. */
  transitionSynonymSet(
    groupId: number, verb: "approve" | "reject" | "reuse", rowVersion?: number,
  ): Promise<KbSynonymSet> {
    return call(setPath(groupId, `/${verb}`), {
      method: "POST", body: rowVersion === undefined ? {} : { row_version: rowVersion },
    });
  },
};

/** Nhãn cấp từ điển (v2 R-47) — cùng chữ với `KB_LEVEL_LABELS` của vòng đời. */
const DICTIONARY_LEVEL_LABELS: Record<string, string> = {
  author: "Nhân viên soạn (Cấp 1)",
  lead: "Trưởng bộ phận (Cấp 2)",
  admin: "Quản trị",
};

export const dictionaryLevelLabel = (v: string | null | undefined): string =>
  (v ? DICTIONARY_LEVEL_LABELS[v] ?? v : "—");

/** v2 — chỉ Cấp 2 / Quản trị được duyệt, sửa, dùng lại và chạy công cụ hàng loạt. */
export const dictionaryCanReview = (v: KbDictionaryLevel | null | undefined): boolean =>
  v === "lead" || v === "admin";

// ── Nhãn tiếng Việt cho từ vựng đóng của backend ─────────────────────────────

const STATUS_LABELS: Record<string, { text: string; cls: string }> = {
  active: { text: "Đang dùng", cls: "bg-status-ok-bg text-status-ok" },
  proposed: { text: "Đề xuất", cls: "bg-status-warn-bg text-status-warn" },
  rejected: { text: "Đã bỏ", cls: "bg-line-soft text-muted" },
};

export const shorthandStatusLabel = (v: string): { text: string; cls: string } =>
  STATUS_LABELS[v] ?? { text: v || "—", cls: "bg-line-soft text-muted" };

/** v2 R-45 — nhãn `action` của một dòng nhập (`KbDictionaryImportAction`). */
const DICTIONARY_IMPORT_ACTION_LABELS: Record<string, { text: string; cls: string }> = {
  new: { text: "Thêm mới (Đề xuất)", cls: "bg-status-ok-bg text-status-ok" },
  overwrite: { text: "Ghi đè mục đang có", cls: "bg-status-warn-bg text-status-warn" },
  skip: { text: "Bỏ qua", cls: "bg-line-soft text-muted" },
  error: { text: "Lỗi — không nhập", cls: "bg-status-err-bg text-status-err" },
};

export const dictionaryImportActionLabel = (v: string): { text: string; cls: string } =>
  DICTIONARY_IMPORT_ACTION_LABELS[v] ?? { text: v || "—", cls: "bg-line-soft text-muted" };

/** v2 R-45 — `reason` máy đọc của dòng bỏ qua; câu lỗi (tiếng Việt) hiện nguyên văn. */
const DICTIONARY_IMPORT_REASON_LABELS: Record<string, string> = {
  shared_entry: "Mục dùng chung — chỉ đọc",
  same_meaning: "Đã có y nguyên",
  kept_existing: "Giữ mục đang có (không ghi đè)",
  reuse: "Dùng lại mục đã bỏ",
};

export const dictionaryImportReasonLabel = (v: string | null | undefined): string =>
  (v ? DICTIONARY_IMPORT_REASON_LABELS[v] ?? v : "");

/**
 * v2 R-45 — chọn cách nhập (form `mode`). Nhãn theo đúng chữ mockup (ô "Khi trùng nghĩa
 * đang dùng"); `hint` là câu giải thích đứng ngay dưới ô chọn.
 */
export const DICTIONARY_IMPORT_MODES: { id: KbDictionaryImportMode; label: string; hint: string }[] = [
  {
    id: "keep", label: "Giữ nghĩa đang dùng",
    hint: "Dòng trùng một từ đang dùng với nghĩa khác sẽ bị BỎ QUA — nghĩa cũ không đổi. Áp dụng khi nhập hàng loạt từ tệp.",
  },
  {
    id: "overwrite", label: "Ghi đè bằng nghĩa mới",
    hint: "Dòng trùng sẽ GHI ĐÈ: viết tắt đổi sang nghĩa mới, bộ đồng nghĩa được GỘP thêm từ mới. "
      + "Có hiệu lực ngay và ghi nhật ký. Mục dùng chung không bao giờ bị ghi đè. Áp dụng khi nhập hàng loạt từ tệp.",
  },
];

/** v2 R-44 — vì sao một đề xuất đồng nghĩa không được ghi. */
const SYNONYM_SKIP_REASON_LABELS: Record<string, string> = {
  shared_entry: "Chạm mục dùng chung",
  term_is_abbreviation: "Một từ đang là viết tắt",
  rejected_by_human: "Người đã bỏ từ này",
  already_in_dictionary: "Đã có trong từ điển",
  touches_multiple_sets: "Nối hai bộ đang có",
  set_full: "Bộ đã đủ 10 từ",
  set_invalid: "Bộ đang có chưa đủ 2 từ đang dùng — sửa bộ trước",
};

export const synonymSkipReasonLabel = (v: string | null | undefined): string =>
  (v ? SYNONYM_SKIP_REASON_LABELS[v] ?? v : "—");

// ── Tab "Từ điển" v2 (R-51 + R-42…R-47, ADR-0098): nhãn loại, lọc, lỗi luật, tóm tắt công cụ ──

/** Bộ đồng nghĩa 2–10 từ (ADR-0098 §2, `kb_synonym_sets.SET_MIN/SET_MAX`). */
export const SYNONYM_SET_MIN = 2;
export const SYNONYM_SET_MAX = 10;

/** Hai loại mục — nhãn + câu nói HÀNH VI ở retrieval (đứng cạnh lựa chọn). */
export const DICTIONARY_TYPES: { id: KbShorthandKind; label: string; option: string; hint: string }[] = [
  {
    id: "abbreviation", label: "Viết tắt", option: "Viết tắt (1 từ ↔ 1 nghĩa)",
    hint: "Hệ thống THAY từ viết tắt trong câu hỏi bằng cụm đầy đủ. Một từ viết tắt chỉ có một nghĩa.",
  },
  {
    id: "synonym", label: "Bộ đồng nghĩa", option: "Bộ đồng nghĩa (nhiều từ ngang nhau)",
    hint: "Ít nhất 2 từ. Các từ ngang nhau: nhân viên gõ từ nào chatbot cũng hiểu như nhau. "
      + "Ví dụ: nghỉ sinh · nghỉ đẻ · nghỉ thai sản. Mỗi từ chỉ thuộc một bộ đang dùng.",
  },
];

export const dictionaryTypeLabel = (k: KbShorthandKind): string =>
  DICTIONARY_TYPES.find((t) => t.id === k)?.label ?? k;

/** Lọc trạng thái (R-51) — cùng thứ tự với mockup. */
export const DICTIONARY_STATUS_FILTERS: { id: "" | KbShorthandStatus; label: string }[] = [
  { id: "", label: "Tất cả" },
  { id: "active", label: "Đang dùng" },
  { id: "proposed", label: "Đề xuất" },
  { id: "rejected", label: "Đã bỏ" },
];

/** Bỏ ô trống, bỏ trùng (không phân biệt hoa/thường), giữ chữ người gõ. */
export function normalizeTerms(raw: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const t of raw.map((s) => s.trim()).filter(Boolean)) {
    const k = t.toLowerCase();
    if (!seen.has(k)) {
      seen.add(k);
      out.push(t);
    }
  }
  return out;
}

/** Bộ có hiệu lực: thành viên đang dùng; bộ đề xuất / đã bỏ: mọi thành viên. */
export function setLiveTerms(set: KbSynonymSet): string[] {
  if (set.status !== "active") return set.terms;
  const pending = new Set(set.pending_terms);
  return set.members.filter((m) => m.status === "active" && !pending.has(m.term)).map((m) => m.term);
}

/** Thành viên chờ duyệt của MỘT bộ đang dùng ("đề xuất thêm vào bộ #X"). */
export function setPendingMembers(set: KbSynonymSet): { id: number | null; term: string }[] {
  const pending = new Set(set.pending_terms);
  return set.members.filter((m) => pending.has(m.term));
}

/**
 * Lọc "Đề xuất" phải gồm cả đề xuất THÊM vào một bộ đang dùng (AI R-45): bộ đó có
 * `status=active` nên backend `?status=proposed` không trả — FE tải không lọc trạng thái
 * rồi giữ bộ `proposed` + bộ có `pending_terms`.
 */
export function setMatchesStatus(set: KbSynonymSet, status: "" | KbShorthandStatus): boolean {
  if (!status) return true;
  if (status === "proposed") return set.status === "proposed" || set.pending_terms.length > 0;
  return set.status === status;
}

/** Thông tin nguồn của một bộ, lấy từ các dòng thành viên (Set không mang `source`). */
export interface DictionarySetMeta {
  source: string | null;
  created_by: string | null;
  source_document_id: number | null;
  note: string | null;
}

export function setMetaByGroup(rows: KbShorthand[]): Map<number, DictionarySetMeta> {
  const out = new Map<number, DictionarySetMeta>();
  for (const r of rows) {
    if (r.kind !== "synonym" || r.group_id == null || out.has(r.group_id)) continue;
    out.set(r.group_id, {
      source: r.source, created_by: r.created_by,
      source_document_id: r.source_document_id, note: r.note,
    });
  }
  return out;
}

const SOURCE_LABELS: Record<string, string> = {
  seed: "Dùng chung (seed)",
  mined: "Đề xuất tự động",
};

/** Cột "Nguồn": người thêm, hoặc seed / đề xuất tự động, kèm văn bản gốc nếu có. */
export function dictionarySourceLabel(m: Partial<DictionarySetMeta> | undefined): string {
  if (!m) return "—";
  const who = (m.source && SOURCE_LABELS[m.source]) || m.created_by || m.source || "—";
  return m.source_document_id ? `${who} · từ văn bản #${m.source_document_id}` : who;
}

// ── lỗi luật từ điển (409 / 422 / 403) ────────────────────────────────────────

export interface DictionaryRuleError {
  code: string | null;
  message: string;
  term?: string;
  /** `SYNONYM_TERM_TAKEN`: bộ đang giữ từ đó (để mở bộ). */
  groupId?: number;
}

export function dictionaryRuleErrorOf(err: unknown, fallback: string): DictionaryRuleError {
  const body = faqErrorBody<{ error?: string; term?: string; group_id?: number }>(err);
  return {
    code: body?.error ?? null,
    message: faqErrorMessage(err, fallback),
    term: typeof body?.term === "string" ? body.term : undefined,
    groupId: typeof body?.group_id === "number" ? body.group_id : undefined,
  };
}

/** "Mở bộ đang giữ từ" — tab cung cấp, mọi chỗ hiện lỗi `SYNONYM_TERM_TAKEN` dùng. */
export type DictionaryShowSet = (target: { groupId: number; term?: string }) => void;
export const DictionaryShowSetContext = createContext<DictionaryShowSet>(() => {});

// ── câu tóm tắt kết quả công cụ (Cấp 2 / Quản trị) ────────────────────────────

/** "Tìm từ mới" — "không có từ mới" là kết quả bình thường, không phải lỗi. */
export function mineNote(r: KbShorthandMineResult): string {
  return r.proposed.length > 0
    ? `Đã quét ${r.scanned} câu hỏi chưa trả lời được và thêm ${r.proposed.length} từ vào hàng Đề xuất: `
      + `${r.proposed.map((p) => p.term).join(", ")}. Điền nghĩa trước khi duyệt.`
    : `Đã quét ${r.scanned} câu hỏi chưa trả lời được — không có từ mới nào.`;
}

function suggestionLine(s: KbSynonymSuggestion): string {
  const terms = s.terms.join(" · ");
  if (s.action === "added_to") return `đề xuất thêm vào bộ #${s.group_id}: ${terms}`;
  if (s.action === "created") return `bộ mới: ${terms}`;
  const sets = s.group_ids?.length ? ` (bộ ${s.group_ids.map((g) => `#${g}`).join(", ")})` : "";
  return `${terms} — ${synonymSkipReasonLabel(s.reason)}${sets}`;
}

/**
 * "Gợi ý đồng nghĩa từ kho" (R-45) nói đủ BA chuyện khác nhau: model không gọi được ·
 * gợi ý bị bỏ vì luật (kèm lý do) · thật sự không có gợi ý mới. Mọi gợi ý chỉ là Đề xuất.
 */
export function suggestNote(r: KbSynonymSuggestResult): string {
  const queue = "Gợi ý chỉ có hiệu lực khi anh chị bấm Duyệt.";
  if (!r.llm.available) {
    return `Chưa gọi được Tím${r.llm.reason ? `: ${r.llm.reason}` : ""}. `
      + `Hàng chờ có ${r.sample.length} gợi ý mẫu. ${queue}`;
  }
  const found = r.proposed.length > 0
    ? `thêm ${r.proposed.length} gợi ý vào hàng Đề xuất (${r.proposed.map(suggestionLine).join(" | ")})`
    : "không có gợi ý mới";
  const skipped = r.skipped.length > 0
    ? ` Bỏ ${r.skipped.length} gợi ý: ${r.skipped.map(suggestionLine).join(" | ")}.`
    : "";
  return `Đã đọc ${r.scanned.chunks} đoạn trong ${r.scanned.documents.length} văn bản — ${found}.${skipped} ${queue}`;
}
