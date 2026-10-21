/**
 * Typed API + nhãn tiếng Việt cho tab "Từ điển" (spec kb-feedback-wave R-8;
 * kb-harness-wave-4 **R-24** ô tìm + policy nhập · **R-23** nhóm đồng nghĩa).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route KB không có prefix `/api` ở backend
 * (ingress strip — rules.md §5.6), FE gọi `<BASE=/api>` + `/kb/shorthand`.
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { call, qs } from "@/lib/http";
import type {
  KbShorthand, KbShorthandImportResult, KbShorthandKind, KbShorthandListResponse,
  KbShorthandMineResult, KbShorthandStatus, KbSynonymMineResult,
} from "@/lib/kbShorthandTypes";

/**
 * Policy khi nhập hàng loạt gặp một từ tenant ĐANG dùng với nghĩa khác (R-24,
 * B Q23 = (a)). Từ vựng ĐÓNG của backend (`kb_shorthand_store.CONFLICTS`):
 *  - `keep`   (mặc định) — giữ nguyên nghĩa đang dùng, dòng đó bị BỎ QUA;
 *  - `upsert` — tệp thắng, ghi đè nghĩa đang dùng.
 * Mã lạ không dựng được ⇒ 422 ở backend; FE chỉ gửi đúng hai giá trị này.
 */
export type KbShorthandImportConflict = "keep" | "upsert";

/** Mặc định của cả backend và FE: không ghi đè im lặng nghĩa người đang dùng. */
export const DEFAULT_IMPORT_CONFLICT: KbShorthandImportConflict = "keep";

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
   * Thêm — hoặc sửa — một mục cho TENANT mình (upsert theo `(tenant, term)`).
   * POST lại cùng `term` của hàng dùng chung = tạo bản riêng, đây là cách duy nhất
   * đổi cách hiểu một từ cho riêng chuỗi mình.
   */
  createShorthand(body: {
    term: string; expansion?: string; kind?: KbShorthandKind;
    status?: KbShorthandStatus; note?: string;
  }): Promise<KbShorthand> {
    return call(`/kb/shorthand`, { method: "POST", body });
  },

  /**
   * Quyết định trên một mục: duyệt (`active`), bỏ (`rejected`), sửa nghĩa, hoặc
   * phân loại lại (`kind`). Hàng dùng chung ⇒ **409 `SHORTHAND_SHARED_READONLY`**
   * kèm câu hướng dẫn (hiện nguyên văn, không dịch lại).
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

  /**
   * Nhập hàng loạt từ tệp CSV/XLSX (**R-18** + **R-24**) — `multipart/form-data`.
   *
   * `dryRun` mặc định **true** đúng như backend: lần gọi đầu là XEM TRƯỚC thuần
   * đọc (phân loại từng dòng + lỗi theo số dòng Excel + số dòng sẽ bỏ qua theo
   * policy), chỉ khi người dùng xác nhận mới gọi lại với `dryRun=false` để ghi.
   * Hai lần gọi cùng một endpoint, không có đường ghi thứ hai.
   *
   * `conflict` (R-24, B Q23 = (a)) là policy cho dòng sẽ GHI ĐÈ một nghĩa đang
   * dùng: `keep` (mặc định) bỏ qua dòng đó, `upsert` cho tệp thắng. Dòng thêm mới
   * luôn land ở cả hai policy. Preview trả `would_skip`/`would_write` cho đúng
   * policy này để người nhập thấy số dòng bị bỏ qua TRƯỚC khi ghi.
   */
  importShorthand(
    file: File, dryRun = true, conflict: KbShorthandImportConflict = DEFAULT_IMPORT_CONFLICT,
  ): Promise<KbShorthandImportResult> {
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", dryRun ? "true" : "false");
    form.append("conflict", conflict);
    return call(`/kb/shorthand/import`, { method: "POST", body: form });
  },

  /**
   * Đề xuất cặp ĐỒNG NGHĨA từ kho văn bản đã nạp (**R-27**) — LLM đọc một cửa sổ
   * corpus có giới hạn, cổng deterministic ở backend loại cặp không có gốc trong
   * văn bản, phần còn lại ghi thành `proposed`.
   *
   * KHÔNG phải cùng việc với `mineShorthand` (từ lạ trong **câu hỏi chưa trả lời
   * được**, không gọi model). Duyệt bằng `patchShorthand` — endpoint đã có, không
   * có cửa accept/reject riêng.
   */
  mineSynonyms(body: { document_id?: number; limit?: number } = {}): Promise<KbSynonymMineResult> {
    return call(`/kb/shorthand/synonyms/mine`, { method: "POST", body });
  },
};

// ── R-23 · gom NHÓM đồng nghĩa từ cạnh (term, expansion), không hiện từng cặp ──

/** Một nhóm đồng nghĩa đã gom: mọi thành viên + dòng đại diện để thao tác. */
export interface KbSynonymGroup {
  /** Khoá ổn định của nhóm (id dòng nhỏ nhất) — dùng cho React key. */
  key: string;
  /** Mọi cách gọi trong nhóm, không trùng, đã sắp xếp ổn định. */
  members: string[];
  /** Các dòng `synonym` tạo nên nhóm (để render thao tác từng dòng). */
  rows: KbShorthand[];
}

/**
 * Gom các dòng `kind='synonym'` thành NHÓM VÔ HƯỚNG (R-23 / ADR-0072).
 *
 * Đồng nghĩa là quan hệ tương đương: mỗi dòng `(term, expansion)` là một CẠNH
 * vô hướng, nhóm của một từ là **thành phần liên thông** nó thuộc về — đúng ngữ
 * nghĩa `expand_query` của backend tính trong tiến trình (handoff T-5: "synonym
 * GROUP membership is the connected component of the (term, expansion) edges").
 * `group_id` KHÔNG có trong payload danh sách (`kb_shorthand_store._COLUMNS`), nên
 * FE dựng lại cùng phân hoạch từ chính các cạnh — khớp dù migration đã gán nhãn
 * hay chưa.
 *
 * Union-find trên chuỗi term đã chuẩn hoá (lower/trim — cùng chuẩn backend lưu).
 * Dòng `abbreviation` KHÔNG tạo cạnh (nó THAY từ, không phải quan hệ tương đương)
 * ⇒ bỏ qua ở đây; chúng vẫn hiện ở bảng phẳng.
 */
export function groupSynonyms(rows: KbShorthand[]): KbSynonymGroup[] {
  const syn = rows.filter((r) => r.kind === "synonym");
  const norm = (s: string) => (s || "").trim().toLowerCase();

  const parent = new Map<string, string>();
  const find = (x: string): string => {
    let root = x;
    while (parent.get(root) !== root) root = parent.get(root) as string;
    // Nén đường đi để lần sau O(1).
    let cur = x;
    while (parent.get(cur) !== root) {
      const next = parent.get(cur) as string;
      parent.set(cur, root);
      cur = next;
    }
    return root;
  };
  const add = (x: string) => {
    if (!parent.has(x)) parent.set(x, x);
  };
  const union = (a: string, b: string) => {
    add(a);
    add(b);
    parent.set(find(a), find(b));
  };

  // Mỗi term là một node; cạnh (term ↔ expansion) nối chúng vào cùng thành phần.
  for (const r of syn) {
    const t = norm(r.term);
    if (!t) continue;
    add(t);
    const e = norm(r.expansion);
    if (e) union(t, e);
  }

  // Gom dòng + nhãn hiển thị theo thành phần của chính term dòng đó.
  const byRoot = new Map<string, { rows: KbShorthand[]; labels: Set<string> }>();
  for (const r of syn) {
    const t = norm(r.term);
    if (!t) continue;
    const root = find(t);
    const bucket = byRoot.get(root) ?? { rows: [], labels: new Set<string>() };
    bucket.rows.push(r);
    // Nhãn hiển thị giữ nguyên chữ người gõ (term + expansion), không phải bản fold.
    if (r.term?.trim()) bucket.labels.add(r.term.trim());
    if (r.expansion?.trim()) bucket.labels.add(r.expansion.trim());
    byRoot.set(root, bucket);
  }

  const groups: KbSynonymGroup[] = [];
  for (const bucket of byRoot.values()) {
    const ids = bucket.rows.map((r) => r.id);
    groups.push({
      key: `g-${Math.min(...ids)}`,
      members: [...bucket.labels].sort((a, b) => a.localeCompare(b, "vi")),
      rows: [...bucket.rows].sort((a, b) => a.id - b.id),
    });
  }
  // Nhóm nhiều thành viên lên trước (chúng là thứ "cặp trùng" cũ gom lại), rồi ổn định theo key.
  groups.sort((a, b) => b.members.length - a.members.length || a.key.localeCompare(b.key));
  return groups;
}

// ── Nhãn tiếng Việt cho từ vựng đóng của backend ─────────────────────────────

/**
 * Nhãn + giải thích HÀNH VI của `kind` (R-8 / AD-14). Mô tả không phải trang trí:
 * chọn sai kind làm câu hỏi bị viết lại sai, nên nó phải đứng cạnh lựa chọn.
 */
export const SHORTHAND_KINDS: {
  id: KbShorthandKind; label: string; hint: string;
}[] = [
  {
    id: "abbreviation", label: "Viết tắt",
    hint: "THAY từ viết tắt trong câu hỏi bằng cụm đầy đủ (vd “ksk” → “khám sức khoẻ”).",
  },
  {
    id: "synonym", label: "Đồng nghĩa",
    hint: "THÊM cách gọi khác vào lúc tìm, vẫn giữ nguyên chữ nhân viên gõ (vd “phép năm” ↔ “nghỉ phép hằng năm”).",
  },
];

/**
 * Nhãn + câu giải thích policy conflict khi nhập (R-24). Cùng phong cách với
 * `SHORTHAND_KINDS`: mô tả đứng cạnh lựa chọn vì nó quyết định nghĩa người đang
 * dùng có bị ghi đè hay không.
 */
export const SHORTHAND_IMPORT_CONFLICTS: {
  id: KbShorthandImportConflict; label: string; hint: string;
}[] = [
  {
    id: "keep", label: "Giữ nghĩa đang dùng",
    hint: "Dòng trùng một từ đang dùng với nghĩa khác sẽ bị BỎ QUA — nghĩa cũ không đổi.",
  },
  {
    id: "upsert", label: "Ghi đè bằng nghĩa trong tệp",
    hint: "Tệp thắng: những dòng đó GHI ĐÈ nghĩa Tím đang dùng để hiểu câu hỏi.",
  },
];

export const shorthandImportConflictHint = (v: KbShorthandImportConflict): string =>
  SHORTHAND_IMPORT_CONFLICTS.find((c) => c.id === v)?.hint ?? "";

const KIND_LABELS: Record<string, string> = {
  abbreviation: "Viết tắt",
  synonym: "Đồng nghĩa",
};

const STATUS_LABELS: Record<string, { text: string; cls: string }> = {
  active: { text: "Đang dùng", cls: "bg-status-ok-bg text-status-ok" },
  proposed: { text: "Đề xuất", cls: "bg-status-warn-bg text-status-warn" },
  rejected: { text: "Đã bỏ", cls: "bg-line-soft text-muted" },
};

/** Mã lạ hiện nguyên trạng — không ẩn đi (từ vựng có thể thêm ở BE trước FE). */
export const shorthandKindLabel = (v: string): string => KIND_LABELS[v] ?? v;

export const shorthandStatusLabel = (v: string): { text: string; cls: string } =>
  STATUS_LABELS[v] ?? { text: v || "—", cls: "bg-line-soft text-muted" };

/**
 * Nhãn + tông màu cho `action` của một dòng nhập hàng loạt (R-18). Khoá là từ vựng
 * backend (`_kb_shorthand_import.ACTIONS`).
 *
 * `update` mang tông CẢNH BÁO có chủ đích: nó ghi đè nghĩa Tím đang dùng, nên không
 * được trông giống "thêm mới" trong bảng xem trước.
 */
const IMPORT_ACTION_LABELS: Record<string, { text: string; cls: string }> = {
  new: { text: "Thêm mới", cls: "bg-status-ok-bg text-status-ok" },
  update: { text: "Ghi đè nghĩa đang dùng", cls: "bg-status-warn-bg text-status-warn" },
  duplicate: { text: "Đã có, bỏ qua", cls: "bg-line-soft text-muted" },
  error: { text: "Lỗi — không nhập", cls: "bg-status-err-bg text-status-err" },
};

export const shorthandImportActionLabel = (v: string): { text: string; cls: string } =>
  IMPORT_ACTION_LABELS[v] ?? { text: v || "—", cls: "bg-line-soft text-muted" };
