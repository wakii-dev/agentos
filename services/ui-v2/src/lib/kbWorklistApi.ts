/**
 * Typed client cho worklist của trang Quản trị kho văn bản
 * (spec kb-harness-wave-4 **R-27** · T-16 · AD-2 · AD-4).
 *
 * Hai read, một module — cùng trả lời "trên màn quản trị có gì cần người xử lý?":
 *  1. `GET /kb/worklist/counts` → MỘT map `{tab_id: n}` cho cả dải tab, FE render
 *     `counts[t.id] ?? 0`, KHÔNG `if` theo tên tab ở bất kỳ phía nào (R-27 (a)).
 *  2. `GET /kb/tables?status=quarantined` → phong bì con trỏ `{items, next_cursor,
 *     has_more}` (api-contract.md §3) — hàng chờ các bảng bị cổng ingest giữ lại.
 *
 * Cùng quy ước với `lib/kbFaqApi.ts`: route KB đăng ký THẲNG, không prefix `/api`
 * (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/api>` + `/kb/...`. Mọi
 * page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { call, qs } from "@/lib/http";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages } from "@/lib/i18n";

const MSG = defineMessages({
  quarantineDuplicateRun: { id: "kb.worklist-api.quarantine-duplicate-run", defaultMessage: "Trùng lần nạp trước", description: "Lý do bảng bị giữ `duplicate_run`" },
  quarantineNoiseToken: { id: "kb.worklist-api.quarantine-noise-token", defaultMessage: "Lẫn ký tự nhiễu", description: "Lý do bảng bị giữ `noise_token`" },
  quarantineCellNotInSource: { id: "kb.worklist-api.quarantine-cell-not-in-source", defaultMessage: "Ô không có trong văn bản nguồn", description: "Lý do bảng bị giữ `cell_not_in_source`" },
  quarantineMeasureNotNumeric: { id: "kb.worklist-api.quarantine-measure-not-numeric", defaultMessage: "Giá trị không phải số", description: "Lý do bảng bị giữ `measure_not_numeric`" },
});

/**
 * Map đếm việc-cần-làm theo **id tab** của `KbAdmin.tsx` (`faq`/`unanswered`/
 * `feedback`/`documents`/`quarantine`). Tab không có tín hiệu worklist thì VẮNG MẶT
 * khỏi map — FE đọc `counts[t.id] ?? 0` nên không hiện badge. Thêm badge cho một tab
 * tương lai = backend thêm một dòng vào registry dữ liệu, không sửa handler ở đây.
 */
export type KbWorklistCounts = Record<string, number>;

/**
 * `kb_table.quarantine_reason` — từ vựng đóng do
 * `knowledge.table_verify.QUARANTINE_REASONS` sở hữu. FE dịch sang tiếng Việt qua
 * bảng tra (mã lạ hiện nguyên trạng, không ẩn đi).
 */
export type KbQuarantineReason =
  | "duplicate_run" | "noise_token" | "cell_not_in_source" | "measure_not_numeric";

/** Một dòng bảng bị giữ ở hàng chờ quarantine (`GET /kb/tables?status=quarantined`). */
export interface KbQuarantinedTable {
  id: number;
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
  section_id: number | null;
  /** Id gấp của bảng (`[a-z0-9]([._-][a-z0-9])*`) — máy đọc, không phải nhãn. */
  table_key: string;
  title: string;
  /** Loại đại lượng (`money`/`percent`/…); có thể `null`. */
  measure: string | null;
  unit: string | null;
  row_count: number;
  status: "quarantined";
  /** Luôn có ở hàng chờ này — vì sao cổng giữ lại. */
  quarantine_reason: string;
  source_hash: string;
  created_at: string;
  updated_at: string;
  /** v2 — văn bản chứa bảng (link "Xử lý một phần", R-29) + phòng ban (R-37). */
  document_id?: number | null;
  document_display_code?: string | null;
  document_title?: string | null;
  department_slug?: string | null;
}

/** Phong bì con trỏ api-contract.md §3 (AD-2) cho hàng chờ quarantine. */
export interface KbQuarantinePage {
  items: KbQuarantinedTable[];
  /** `null` ở trang cuối. */
  next_cursor: string | null;
  has_more: boolean;
}

/** Tham số trang quarantine — con trỏ mờ + `limit` (backend kẹp, không reject). */
export interface KbQuarantineParams {
  cursor?: string;
  limit?: number;
  /** v2 — chỉ bảng của một văn bản (≥ 1; < 1 ⇒ 422). */
  document_id?: number;
}

export const kbWorklistApi = {
  /**
   * Badge cho cả dải tab trong MỘT request (R-27 (a)). Backend bọc một lớp
   * `{counts: {...}}`; ở đây bóc ra đúng map để nơi gọi dùng `counts[t.id] ?? 0`.
   */
  async counts(): Promise<KbWorklistCounts> {
    const r = await call<{ counts?: KbWorklistCounts }>(`/kb/worklist/counts`);
    return r.counts ?? {};
  },

  /**
   * Một trang bảng bị quarantine, mới nhất trước (R-27 (b)). `status=quarantined`
   * là view duy nhất được phục vụ; con trỏ giả ⇒ backend trả 400, không im lặng về
   * trang 1.
   */
  quarantine(params: KbQuarantineParams = {}): Promise<KbQuarantinePage> {
    return call(`/kb/tables${qs({ status: "quarantined", ...params })}`);
  },
};

// ── Nhãn tiếng Việt cho từ vựng đóng của backend (một chỗ — rules.md §3.7) ────

/** `table_verify.QUARANTINE_REASONS` → tiếng Việt. Mã lạ hiện nguyên trạng. */
const QUARANTINE_REASON_LABELS: Record<string, string> = translatedTable({
  duplicate_run: MSG.quarantineDuplicateRun,
  noise_token: MSG.quarantineNoiseToken,
  cell_not_in_source: MSG.quarantineCellNotInSource,
  measure_not_numeric: MSG.quarantineMeasureNotNumeric,
});

export const quarantineReasonLabel = (v: string): string =>
  QUARANTINE_REASON_LABELS[v] ?? (v || "—");
