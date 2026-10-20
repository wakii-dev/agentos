/**
 * Gọi API của core trong E2E — và dọn những gì lane đã publish (TD-0613).
 *
 * ## Vì sao gọi **từ trong trình duyệt** (không qua `context.request`, không Bearer)
 * - T-36 (ADR-0068) bỏ token khỏi `localStorage`: phiên là cookie `HttpOnly` của BFF,
 *   request đổi trạng thái cần thêm header CSRF double-submit (`src/lib/http.ts`).
 *   Đọc `localStorage["agentos-v2.token"]` như trước giờ luôn ra `null`.
 * - `agentos.test` CỐ Ý không nằm trong `/etc/hosts`; lane ghim host bằng
 *   `--host-resolver-rules` của Chromium — chỉ áp cho network stack của trình duyệt.
 *   `context.request` chạy ở Node nên sẽ `ENOTFOUND agentos.test`.
 * `fetch` trong trang giải đúng host và dùng CHÍNH phiên cookie + CSRF mà app thật
 * dùng — kiểm cả đường đi thật, không mint credential riêng.
 */
import type { Page } from "@playwright/test";

export interface ApiResult<T> {
  status: number;
  body: T | null;
  text: string;
}

/** `path` là path của core (vd `/workflows`) — đi qua proxy `/bff/api`. */
export async function apiCall<T>(
  page: Page,
  path: string,
  init: { method?: string; body?: unknown } = {},
): Promise<ApiResult<T>> {
  return page.evaluate(
    async ({ path: p, method, body }) => {
      const csrf = document.cookie
        .split("; ")
        .map((pair) => pair.split("="))
        .find(([name]) => name === "__Host-agentos_csrf" || name === "agentos_csrf")?.[1];
      const res = await fetch(`/bff/api${p}`, {
        method,
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(csrf ? { "X-CSRF-Token": decodeURIComponent(csrf) } : {}),
        },
        ...(body === null ? {} : { body: JSON.stringify(body) }),
      });
      const text = await res.text();
      let parsed: unknown = null;
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = null;
      }
      return { status: res.status, body: parsed, text };
    },
    { path, method: init.method ?? "GET", body: init.body ?? null },
  ) as Promise<ApiResult<T>>;
}

interface WorkflowRow {
  id: string;
  name: string;
  status: string;
  created_by?: string | null;
}

/** Tiền tố chung của mọi dữ liệu lane (`e2e-ui-`, `e2e-recon-`, …). */
export const LANE_PREFIX = "e2e-";

/**
 * Thu hồi (deprecate) mọi quy trình ĐANG published của người đăng nhập có tên
 * thoả `match` — dùng trong `afterAll` của lane đã kích hoạt quy trình.
 *
 * Thu hồi = rời trạng thái `published` ⇒ không còn là ứng viên định tuyến ý định
 * (ví dụ ý định vẫn nằm trong kho nhưng RBAC không cho chấm điểm). Bản ghi + các
 * lần chạy được giữ. Chỉ chủ mới thu hồi được (API trả 403 cho người khác), nên
 * hàm này không bao giờ chạm dữ liệu của lát việc khác. Trả về các lỗi — rỗng là
 * đã dọn sạch; KHÔNG nuốt lỗi.
 */
export async function retireWorkflows(
  page: Page,
  q: string,
  match: (name: string) => boolean,
  reason = "e2e-ui lane artefact",
): Promise<string[]> {
  const me = await apiCall<{ username?: string; sub?: string }>(page, "/auth/me");
  const username = me.body?.username ?? me.body?.sub ?? "";
  const listed = await apiCall<{ items?: WorkflowRow[] }>(
    page,
    `/workflows?q=${encodeURIComponent(q)}&page_size=200`,
  );
  if (listed.status !== 200) return [`GET /workflows → ${listed.status} ${listed.text.slice(0, 160)}`];
  const errors: string[] = [];
  for (const wf of listed.body?.items ?? []) {
    if (wf.status !== "published" || !match(wf.name)) continue;
    if (username && wf.created_by && wf.created_by !== username) continue;
    const res = await apiCall(page, `/workflows/${wf.id}/deprecate`, {
      method: "POST",
      body: { reason },
    });
    if (res.status !== 200) errors.push(`${wf.id}: ${res.status} ${res.text.slice(0, 160)}`);
  }
  return errors;
}

/**
 * Tuổi (ms) của một mốc lane dạng `<prefix><Date.now() base36>` ở đầu tên, hoặc
 * `null` khi tên không mang mốc đó. Dùng để dọn phần lần chạy TRƯỚC bỏ lại (lane
 * chết giữa chừng không chạy được `afterAll`) mà không đụng lần chạy song song.
 */
export function laneMarkerAgeMs(name: string, prefix: string, now = Date.now()): number | null {
  if (!name.startsWith(prefix)) return null;
  const stamp = parseInt(name.slice(prefix.length).split(/[\s-]/)[0] ?? "", 36);
  return Number.isFinite(stamp) && stamp > 0 ? now - stamp : null;
}
