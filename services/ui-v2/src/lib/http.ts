/**
 * HTTP client mỏng cho UI-V2. Mọi request đi qua đây (rules.md §3.7: cấm raw fetch
 * trong page/component — gọi qua lib/api). Tự gắn Bearer, xử lý 401 → về /login.
 */
import { authToken, clearAuthToken, LOCALE_KEY } from "@/lib/authToken";
import { getApiBase } from "@/lib/runtimeConfig";
import { queryClient } from "@/lib/queryClient";

export const BASE = getApiBase();

export class ApiError extends Error {
  status: number;
  body: string;
  constructor(status: number, statusText: string, body: string) {
    super(`${status} ${statusText}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

/** Dựng querystring từ params đã định nghĩa (bỏ undefined/null/""). */
export function qs(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, String(x)));
    else sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

function redirectToLogin(reason: string): void {
  clearAuthToken();
  queryClient.clear();
  if (typeof window === "undefined") return;
  if (window.location.pathname === "/login") return;
  const next = window.location.pathname + window.location.search;
  // External-ish redirect ra trang login (không phải nav nội bộ trong 1 route) —
  // dùng assign vì cần reset toàn app state. rules.md §3.7 cho phép kèm comment.
  window.location.assign(`/login?next=${encodeURIComponent(next)}&reason=${encodeURIComponent(reason)}`);
}

export interface CallOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  /** Ném ApiError 401 thay vì bounce về /login (cho caller xử lý inline). */
  noAuthRedirect?: boolean;
}

export async function call<T = unknown>(path: string, opts: CallOptions = {}): Promise<T> {
  const { noAuthRedirect, ...rest } = opts;
  const headers: Record<string, string> = { ...(rest.headers as Record<string, string>) };
  const t = authToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  headers["Accept-Language"] = localStorage.getItem(LOCALE_KEY) || "vi";

  let body: BodyInit | undefined;
  if (rest.body && !(rest.body instanceof FormData) && typeof rest.body !== "string") {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(rest.body);
  } else {
    body = rest.body as BodyInit | undefined;
  }

  const res = await fetch(`${BASE}${path}`, { ...rest, headers, body });

  if (res.status === 401) {
    if (noAuthRedirect) {
      const raw = await res.text().catch(() => "");
      clearAuthToken();
      throw new ApiError(401, res.statusText, raw);
    }
    redirectToLogin("expired");
    throw new ApiError(401, "Unauthorized", "");
  }
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new ApiError(res.status, res.statusText, text);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}
