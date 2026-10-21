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
  /** `null` ⇒ hàng DÙNG CHUNG (seed cho cả tập đoàn). */
  tenant_id: string | null;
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
   * `tenant_id === null` — backend tính sẵn. Hàng dùng chung **read-only** qua API
   * này: PATCH trả 409 `SHORTHAND_SHARED_READONLY`, cách sửa cho riêng chuỗi mình
   * là POST cùng `term` để tạo bản riêng.
   */
  shared: boolean;
}

/**
 * Dòng từ điển như các endpoint GHI THEO LÔ trả về (`/import`,
 * `/synonyms/mine`): cùng projection `kb_shorthand_store._COLUMNS` nhưng **không**
 * có `shared` — khoá đó do route danh sách/PATCH tính thêm. Không khai `shared`
 * thành optional ở `KbShorthand` để màn quản trị không bao giờ đọc `undefined` rồi
 * coi một hàng dùng chung là sửa được.
 */
export type KbShorthandRow = Omit<KbShorthand, "shared">;

/**
 * `GET /kb/shorthand`. `statuses`/`kinds` là từ vựng backend gửi kèm dữ liệu ⇒ FE
 * đọc từ đây thay vì tự đánh lại (hai bản copy là cách chúng lệch nhau).
 */
export interface KbShorthandListResponse {
  shorthand: KbShorthand[];
  count: number;
  statuses: string[];
  kinds: string[];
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

// ── R-18 · nhập hàng loạt từ tệp CSV/XLSX ─────────────────────────────────────

/**
 * Phân loại MỘT DÒNG của tệp (`_kb_shorthand_import.ACTIONS`):
 *  - `new` — thêm mới;
 *  - `update` — **ghi đè** nghĩa đang dùng (có `current_expansion` để cảnh báo);
 *  - `duplicate` — đã có y nguyên, bỏ qua (đây là lý do nhập lại cùng tệp không
 *    thêm gì — idempotent);
 *  - `error` — dòng bị từ chối, `error` nói rõ vì sao.
 */
export type KbShorthandImportAction = "new" | "update" | "duplicate" | "error";

/** Một dòng trong báo cáo nhập. `line` là **số dòng trong Excel** (header = dòng 1). */
export interface KbShorthandImportRow {
  line: number;
  term: string;
  expansion: string;
  kind: KbShorthandKind;
  note: string;
  action: KbShorthandImportAction;
  /** Câu tiếng Việt của backend (vd "thiếu nghĩa đầy đủ") — hiện nguyên văn. */
  error: string | null;
  /** Chỉ có với `update`: nghĩa Tím ĐANG dùng và sẽ bị ghi đè. */
  current_expansion?: string;
  /**
   * Chỉ có với `update` (R-24): policy hiện tại có GIỮ dòng này lại không. `true`
   * = sẽ bị bỏ qua (policy `keep`), `false` = sẽ ghi đè (policy `upsert`).
   */
  would_skip?: boolean;
}

/**
 * Đếm theo `action` + `total` (dòng trống hoàn toàn KHÔNG tính vào `total`).
 *
 * `conflict`/`would_write`/`would_skip` (R-24) là hệ quả của policy đã chọn cho
 * lần nhập: `would_skip` chính là **số dòng sẽ bị bỏ qua** (duplicate + các dòng
 * `update` mà policy `keep` giữ lại), hiện cho người nhập thấy TRƯỚC khi ghi.
 */
export interface KbShorthandImportSummary {
  total: number;
  new: number;
  update: number;
  duplicate: number;
  error: number;
  conflict?: "keep" | "upsert";
  would_write?: number;
  would_skip?: number;
}

/**
 * `POST /kb/shorthand/import` (R-18 + R-24). `dry_run=true` (mặc định) là **xem
 * trước thuần đọc**: `applied === null`, không ghi gì. `dry_run=false` ghi các
 * dòng `new`/`update` (theo policy `conflict`) trong MỘT transaction và trả
 * `applied`.
 *
 * `columns` là field → **tên cột thật trong tệp** (backend so khớp không dấu,
 * không phân biệt hoa/thường) ⇒ màn hiện lại để người nhập biết cột nào đã được
 * hiểu là gì, thay vì đoán.
 */
export interface KbShorthandImportResult {
  filename: string;
  columns: Record<string, string>;
  summary: KbShorthandImportSummary;
  rows: KbShorthandImportRow[];
  /**
   * `applied` (R-24): `overwritten`/`conflict` chỉ có khi `dry_run=false`.
   * `skipped` = duplicate + các dòng policy `keep` giữ lại.
   */
  applied:
    | { written: number; skipped: number; errors: number; overwritten?: number; conflict?: "keep" | "upsert" }
    | null;
  dry_run: boolean;
}

// ── R-27 · đề xuất đồng nghĩa từ kho văn bản (HITL) ───────────────────────────

/**
 * Cặp model đoán đúng dạng nhưng từ điển **đã có quyết định của người**
 * (`active`/`rejected`) ⇒ KHÔNG ghi lại. Báo ra để "model không tìm thấy gì" và
 * "anh chị đã quyết rồi" không trông giống nhau.
 */
export interface KbSynonymSkipped {
  term: string;
  expansion: string;
  /** `already_in_dictionary` — mã máy đọc của backend. */
  reason: string;
}

/**
 * `POST /kb/shorthand/synonyms/mine` (R-27).
 *
 * `proposed` + `sample` là hàng `status='proposed'` — **chưa bao giờ** tự vào từ
 * điển; người duyệt bằng `PATCH /kb/shorthand/{id}` (không có endpoint
 * accept/reject riêng). `sample` được seed mỗi lần gọi (idempotent) nên hàng chờ
 * không bao giờ rỗng.
 *
 * `llm.available=false` + `llm.reason` = **vẫn 200**: endpoint model chết hoặc chưa
 * có văn bản nào `ready`. Màn phải nói "chưa gọi được Tím: <reason>", KHÔNG được
 * dịch thành "không có đề xuất" (degrade-to-resolvable).
 *
 * `admitted_pairs`/`offered_pairs` CHỈ có khi model đã trả lời (hai nhánh trả sớm
 * không đặt khoá này) ⇒ optional, không được đọc như `0`.
 */
export interface KbSynonymMineResult {
  document_id: number | null;
  scanned: { chunks: number; chars: number; documents: number[] };
  proposed: KbShorthandRow[];
  skipped: KbSynonymSkipped[];
  sample: KbShorthandRow[];
  llm: { available: boolean; model: string | null; reason: string | null };
  admitted_pairs?: number;
  offered_pairs?: number;
}

