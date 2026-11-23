/**
 * Bộ lọc trang Phiếu duyệt (spec approvals-filter, R-1…R-9, R-12): kiểu dùng chung, chuyển bộ lọc
 * ↔ tham số API (`GET /approvals`) ↔ tham số URL của trang. Hàm thuần, không đụng React/mạng.
 * Lọc thật chạy ở server; FE chỉ dựng tham số và đọc/ghi URL (không có bản lọc song song ở client).
 *
 * Ngày: người dùng chọn theo ngày ĐỊA PHƯƠNG (`yyyy-mm-dd`); gửi lên API thành instant ISO-8601 có
 * offset — đầu ngày `00:00:00.000`, cuối ngày `23:59:59.999` — để khoảng lọc bao trọn ngày cuối.
 */

/** Giá trị đặc biệt của priority/project = "phiếu không có giá trị" (khớp `_approval_filters.py`). */
export const UNSET_TOKEN = "__none__";

/** `failed` = tab "Chạy lỗi" (spec approvals-rejected-block-failed-runs): không phải trạng thái phiếu, không có bộ lọc. */
export type ApprovalTabId = "pending" | "approved" | "rejected" | "all" | "failed";

/** `from`/`to` = `yyyy-mm-dd` theo giờ địa phương; "" = không giới hạn đầu đó. */
export interface ApprovalFilters {
  q: string;
  priority: string[];
  project: string[];
  from: string;
  to: string;
  by: string[];
}

export const EMPTY_FILTERS: ApprovalFilters = { q: "", priority: [], project: [], from: "", to: "", by: [] };

/** Thứ tự danh sách (spec approvals-filter-v2 R-5): khoá sắp do server quyết định theo từng phiếu. */
export type ApprovalSort = "newest" | "oldest";
export const DEFAULT_SORT: ApprovalSort = "newest";

/** `?sort=oldest` ⇒ oldest; vắng / giá trị lạ ⇒ mặc định (link cũ vẫn mở được). */
export function sortFromParams(p: URLSearchParams): ApprovalSort {
  return p.get("sort") === "oldest" ? "oldest" : DEFAULT_SORT;
}

/** Giá trị ghi lên URL; mặc định (newest) trả null ⇒ khoá bị bỏ khỏi URL. */
export function sortToParams(sort: ApprovalSort): string | null {
  return sort === DEFAULT_SORT ? null : sort;
}

/** `2026-11-17` → `17/11/2026`; chuỗi không đúng dạng giữ nguyên (không đoán). */
export function displayDate(iso: string): string {
  const m = YMD_RE.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

/** Option của bộ lọc từ `GET /approvals/facets` (cùng tập phiếu người đọc được thấy). */
export interface ApprovalFacets {
  priorities: string[];
  projects: string[];
  deciders: string[];
  has_no_priority: boolean;
  has_no_project: boolean;
}

/** Độ dài tối đa của ô tìm — khớp giới hạn `ticket` ở server (quá ⇒ 422); ô nhập đặt `maxLength` theo đây. */
export const Q_MAX_LENGTH = 100;
const VALUE_MAX_LENGTH = 320;
const PROJECT_RE = /^[A-Za-z][A-Za-z0-9_]*$/;
const YMD_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** Phiếu chưa quyết định không có người duyệt ⇒ tab Chờ duyệt không có bộ lọc này. */
export function tabHasDecider(tab: ApprovalTabId): boolean {
  return tab !== "pending";
}

/** Số NHÓM lọc đang bật (priority, project, khoảng ngày = 1, người duyệt). Ô tìm không tính. */
export function activeFilterCount(f: ApprovalFilters): number {
  return [f.priority.length > 0, f.project.length > 0, Boolean(f.from || f.to), f.by.length > 0]
    .filter(Boolean).length;
}

/** Có lọc nào đang bật không (kể cả ô tìm). */
export function isFilterActive(f: ApprovalFilters): boolean {
  return f.q.trim() !== "" || activeFilterCount(f) > 0;
}

/** Từ > Đến (chuỗi `yyyy-mm-dd` so sánh đúng thứ tự thời gian) ⇒ báo lỗi tại ô, không trả 0 kết quả im lặng. */
export function dateRangeInvalid(f: ApprovalFilters): boolean {
  return Boolean(f.from && f.to && f.from > f.to);
}

/** `yyyy-mm-dd` thật trong lịch (loại `2026-02-30`, `2026-13-01`) ⇒ [năm, tháng 1-12, ngày]; sai ⇒ null. */
function parseYmd(s: string): [number, number, number] | null {
  const m = YMD_RE.exec(s);
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const dt = new Date(y, mo - 1, d);
  const ok = dt.getFullYear() === y && dt.getMonth() === mo - 1 && dt.getDate() === d;
  return ok ? [y, mo, d] : null;
}

const pad = (n: number, width = 2): string => String(n).padStart(width, "0");

/** Ngày địa phương → instant ISO-8601 có offset của CHÍNH thời điểm đó (đúng cả khi qua DST). */
function localInstant(ymd: string, endOfDay: boolean): string | undefined {
  const parts = parseYmd(ymd);
  if (!parts) return undefined;
  const [y, mo, d] = parts;
  const dt = endOfDay ? new Date(y, mo - 1, d, 23, 59, 59, 999) : new Date(y, mo - 1, d, 0, 0, 0, 0);
  const offset = -dt.getTimezoneOffset(); // phút, dương = phía đông UTC
  const sign = offset >= 0 ? "+" : "-";
  const abs = Math.abs(offset);
  const date = `${pad(dt.getFullYear(), 4)}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`;
  const time = `${pad(dt.getHours())}:${pad(dt.getMinutes())}:${pad(dt.getSeconds())}.${pad(dt.getMilliseconds(), 3)}`;
  return `${date}T${time}${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

/**
 * Bộ lọc → tham số `GET /approvals` (tên tham số của API). Nhóm rỗng bị bỏ; `from`/`to` sai định dạng
 * cũng bỏ (không bao giờ gửi chuỗi ngày rác lên server). Khoảng Từ > Đến vẫn được gửi để server trả 422 —
 * trang chặn ở ô (`dateRangeInvalid`) trước khi gọi.
 */
export function filtersToQuery(f: ApprovalFilters): Record<string, string | string[] | undefined> {
  const ticket = f.q.trim();
  return {
    ticket: ticket || undefined,
    priority: f.priority.length ? f.priority : undefined,
    project: f.project.length ? f.project : undefined,
    decided_by: f.by.length ? f.by : undefined,
    created_from: f.from ? localInstant(f.from, false) : undefined,
    created_to: f.to ? localInstant(f.to, true) : undefined,
  };
}

/** Đọc một tham số danh sách ngăn bằng dấu phẩy; mỗi phần tử qua `normalize` (null ⇒ bỏ), khử trùng, giữ thứ tự. */
function listParam(p: URLSearchParams, key: string, normalize: (v: string) => string | null): string[] {
  const out: string[] = [];
  for (const part of p.getAll(key).join(",").split(",")) {
    const v = normalize(part.trim());
    if (v && !out.includes(v)) out.push(v);
  }
  return out;
}

const textValue = (v: string): string | null => (v && v.length <= VALUE_MAX_LENGTH ? v : null);
const projectValue = (v: string): string | null =>
  v === UNSET_TOKEN ? v : PROJECT_RE.test(v) && v.length <= VALUE_MAX_LENGTH ? v.toUpperCase() : null;
const dateValue = (v: string | null): string => (v && parseYmd(v) ? v : "");

/**
 * Tham số URL của trang → bộ lọc. Giá trị sai bị BỎ im lặng (chỉ phía FE; server vẫn 422 nếu nhận rác).
 * `by` bị bỏ khi tab không có người duyệt. Ô tìm quá `Q_MAX_LENGTH` bị bỏ.
 */
export function filtersFromParams(p: URLSearchParams, tab: ApprovalTabId): ApprovalFilters {
  const q = p.get("q") ?? "";
  return {
    q: q.length <= Q_MAX_LENGTH ? q : "",
    priority: listParam(p, "priority", textValue),
    project: listParam(p, "project", projectValue),
    from: dateValue(p.get("from")),
    to: dateValue(p.get("to")),
    by: tabHasDecider(tab) ? listParam(p, "by", textValue) : [],
  };
}

/** Bộ lọc → tham số URL (chỉ các khoá bộ lọc, không gồm `tab`). Nhóm rỗng bỏ; `by` bỏ khi tab không hỗ trợ. */
export function filtersToParams(f: ApprovalFilters, tab: ApprovalTabId): URLSearchParams {
  const p = new URLSearchParams();
  if (f.q !== "") p.set("q", f.q);
  if (f.priority.length) p.set("priority", f.priority.join(","));
  if (f.project.length) p.set("project", f.project.join(","));
  if (dateValue(f.from)) p.set("from", f.from);
  if (dateValue(f.to)) p.set("to", f.to);
  if (tabHasDecider(tab) && f.by.length) p.set("by", f.by.join(","));
  return p;
}
