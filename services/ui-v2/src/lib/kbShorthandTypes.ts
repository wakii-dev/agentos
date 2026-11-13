/**
 * Từ điển cách gọi của nhân viên — viết tắt + đồng nghĩa (spec kb-feedback-wave R-8).
 *
 * Tên backend là `kb_shorthand` (`/kb/shorthand`), nhãn trên màn là "Từ điển"; giữ
 * tên backend trong code để grep một lượt ra cả hai phía (rules.md §13.1).
 *
 * Tên field giữ ĐÚNG snake_case của
 * `services/runtime/ai/kb_shorthand_store.py` + `services/api/routes_kb_shorthand.py`.
 */

/**
 * `kb_shorthand.kind` — từ vựng ĐÓNG (`kb_shorthand_store.KINDS`).
 *
 * Đây KHÔNG chỉ là nhãn phân loại, nó là HÀNH VI ở retrieval (AD-14):
 * `abbreviation` **THAY** từ trong câu hỏi, `synonym` **THÊM** vào truy vấn và giữ
 * nguyên cụm gốc. Chọn sai kind ⇒ câu hỏi bị viết lại sai, nên màn quản trị phải
 * nói rõ sự khác nhau này.
 */
export type KbShorthandKind = "abbreviation" | "synonym";

/** `kb_shorthand.status` — `proposed` là hàng chờ người duyệt (mining tạo ra). */
export type KbShorthandStatus = "active" | "proposed" | "rejected";

export interface KbShorthand {
  id: number;
  term: string;
  /** Rỗng với hàng `proposed` do mining sinh — người phải điền (HITL). */
  expansion: string;
  kind: KbShorthandKind;
  status: KbShorthandStatus;
  /** `seed` · `mined` · `manual` — nguồn của dòng, chỉ để hiển thị. */
  source: string | null;
  /** Với hàng mined: một câu hỏi ví dụ đã gặp từ này. */
  note: string | null;
  created_by: string | null;
  created_at: string | null;
  updated_at: string | null;
  /**
   * Văn bản đã sinh ra đề xuất này (R-27 — `kb_shorthand.source_document_id`);
   * `null` với mục nhập tay / seed / mining từ câu chưa trả lời được. Additive
   * (handoff stage-2-2H §2.4): mọi endpoint `/kb/shorthand*` nay đều trả khoá này.
   */
  source_document_id: number | null;
  /**
   * Backend tính sẵn (R-21: `_kb_response` thay `tenant_id` bằng `shared`). v2 (ADR-0098):
   * mục dùng chung **chỉ đọc với mọi người** — PATCH trả 409 `SHARED_ENTRY_READONLY`, và
   * KHÔNG còn ghi đè bằng bản riêng cùng `term`.
   */
  shared: boolean;
  /**
   * v2 R-43 — bộ đồng nghĩa của dòng (`/kb/shorthand/synonym-sets/{group_id}`); `null` với
   * viết tắt. Optional về KIỂU chỉ vì bản backend trước v2 không trả.
   */
  group_id?: number | null;
  /** v2 — đổi ở mọi lần ghi (µs của `updated_at`). */
  row_version?: number;
}

/**
 * v2 R-47 — cấp của người xem trong từ điển (`dictionary_access`): `author` = Cấp 1 (chỉ
 * gửi đề xuất), `lead` = Cấp 2 và `admin` = Quản trị (thêm có hiệu lực, duyệt, sửa,
 * dùng lại, công cụ hàng loạt). Không có cấp ở phòng ban nào ⇒ 403 `DICTIONARY_FORBIDDEN`.
 */
export type KbDictionaryLevel = "author" | "lead" | "admin";

/**
 * `GET /kb/shorthand`. `statuses`/`kinds` là từ vựng backend gửi kèm dữ liệu ⇒ FE
 * đọc từ đây thay vì tự đánh lại (hai bản copy là cách chúng lệch nhau).
 */
export interface KbShorthandListResponse {
  shorthand: KbShorthand[];
  count: number;
  statuses: string[];
  kinds: string[];
  /** v2 — cấp từ điển của người xem (quyết định nút nào hiện). */
  my_level?: KbDictionaryLevel;
}

/** `POST /kb/shorthand` — với `kind=synonym` kèm `set` (bộ 2 từ vừa tạo). */
export type KbShorthandCreated = KbShorthand & { set?: KbSynonymSet };

// ── v2 R-43 · bộ đồng nghĩa (`/kb/shorthand/synonym-sets`) ────────────────────

/** Một thành viên của bộ; `id: null` = đầu cạnh trước v2 chưa có dòng riêng. */
export interface KbSynonymSetMember {
  id: number | null;
  term: string;
  status: KbShorthandStatus;
}

/**
 * Một bộ đồng nghĩa (2–10 từ). `group_id` = id thành viên nhỏ nhất — có thể ĐỔI khi
 * thành viên đó rời bộ, nên sau mọi lần ghi dùng `group_id` backend trả về.
 */
export interface KbSynonymSet {
  group_id: number;
  /** Bộ dùng chung — chỉ đọc. */
  shared: boolean;
  status: KbShorthandStatus;
  terms: string[];
  members: KbSynonymSetMember[];
  /** Đề xuất thêm vào một bộ ĐANG dùng ("đề xuất thêm vào bộ"). */
  pending_terms: string[];
  /** Gửi lại ở PUT / approve / reject / reuse (cũ ⇒ 409 `STALE_VERSION`). */
  row_version: number;
  updated_at: string;
}

export interface KbSynonymSetList {
  sets: KbSynonymSet[];
  count: number;
  my_level: KbDictionaryLevel;
}

/** `POST /kb/shorthand/synonym-sets` — bỏ `status` ⇒ Cấp 1 thành `proposed`, Cấp 2 `active`. */
export interface KbSynonymSetCreateInput {
  terms: string[];
  status?: "active" | "proposed";
  note?: string;
}

/** `PUT …/{group_id}` — bộ trở thành đúng `terms`; thành viên bị bỏ ⇒ Đã bỏ. */
export interface KbSynonymSetPutInput {
  terms: string[];
  status?: KbShorthandStatus | null;
  row_version?: number | null;
}

/** Đề xuất đồng nghĩa của AI / bộ mẫu (v2 R-44) — luôn `proposed`, không tự có hiệu lực. */
export interface KbSynonymSuggestion {
  action: "created" | "added_to" | "skipped";
  /** Các từ đề xuất (`added_to`: các từ được thêm vào bộ). */
  terms: string[];
  group_id?: number;
  /** Chỉ ở `skipped`. */
  reason?:
    | "shared_entry" | "term_is_abbreviation" | "rejected_by_human" | "already_in_dictionary"
    | "touches_multiple_sets" | "set_full" | "set_invalid";
  /** Chỉ ở `touches_multiple_sets`. */
  group_ids?: number[];
}

/** `POST /kb/shorthand/synonyms/mine` theo hợp đồng v2 (`kbShorthandApi.suggestSynonymSets`). */
export interface KbSynonymSuggestResult {
  document_id: number | null;
  scanned: { chunks: number; chars: number; documents: number[] };
  proposed: KbSynonymSuggestion[];
  skipped: KbSynonymSuggestion[];
  sample: KbSynonymSuggestion[];
  shorthand: KbShorthandMineResult;
  llm: { available: boolean; model: string | null; reason: string | null };
  admitted_pairs?: number;
  offered_pairs?: number;
}

// ── v2 R-45 · nhập từ điển hàng loạt (`POST /kb/shorthand/import`, form `mode`) ──

/** Dòng làm thay đổi một mục đang có: `keep` bỏ qua (mặc định), `overwrite` áp dụng. */
export type KbDictionaryImportMode = "keep" | "overwrite";

/** Phân loại một dòng (`_kb_shorthand_import.ACTIONS`). */
export type KbDictionaryImportAction = "new" | "overwrite" | "skip" | "error";

export interface KbDictionaryImportRow {
  /** Số dòng trong tệp. */
  line: number;
  /** Dòng như đã đọc. */
  text: string;
  /** `null` khi dòng không phân tích được. */
  kind: KbShorthandKind | null;
  terms: string[];
  /** Nghĩa của viết tắt (rỗng với bộ đồng nghĩa). */
  expansion: string;
  action: KbDictionaryImportAction;
  /** `shared_entry` · `same_meaning` · `kept_existing` · `reuse`, hoặc câu lỗi tiếng Việt. */
  reason: string | null;
  /** Mã luật ở dòng `error` (`TERM_EXISTS`, `SYNONYM_TERM_TAKEN`, …). */
  code?: string;
  current_expansion?: string;
  group_id?: number;
  current_terms?: string[];
  set_status?: KbShorthandStatus;
  /** Các từ một dòng `overwrite` thêm vào bộ. */
  merge_terms?: string[];
}

export interface KbDictionaryImportSummary {
  new: number;
  overwrite: number;
  skip: number;
  error: number;
  total: number;
  mode: KbDictionaryImportMode;
  /** `new` + `overwrite`. */
  would_write: number;
}

/** Xem trước (`dry_run=true`, `applied: null`) hoặc kết quả ghi (MỘT transaction). */
export interface KbDictionaryImportPlan {
  filename: string;
  mode: KbDictionaryImportMode;
  summary: KbDictionaryImportSummary;
  rows: KbDictionaryImportRow[];
  applied: { written: number; mode: KbDictionaryImportMode; skipped: number; errors: number } | null;
  dry_run: boolean;
}

/** `POST /kb/shorthand/mine` — một ứng viên vừa được ghi thành hàng `proposed`. */
export interface KbShorthandProposal {
  id: number;
  term: string;
  /** Số câu hỏi (không trả lời được) có chứa từ này. */
  hits: number;
  /** Câu hỏi ví dụ — ngữ cảnh để người điền nghĩa cho đúng. */
  example: string;
}

/**
 * Kết quả mining (deterministic, KHÔNG gọi model): quét `scanned` câu hỏi chưa trả
 * lời được, lọc ra `candidates` từ lạ, ghi `proposed` dòng mới. Chạy lại an toàn —
 * từ đã biết/đã bị bỏ bị anti-join ra, nên `proposed` rỗng là bình thường.
 */
export interface KbShorthandMineResult {
  scanned: number;
  candidates: number;
  proposed: KbShorthandProposal[];
}
