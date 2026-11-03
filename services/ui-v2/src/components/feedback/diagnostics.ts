/**
 * Ngữ cảnh tự gom cho báo cáo (spec platform-feedback R-6, AD-14).
 *
 * - `installDiagnostics()` (idempotent) bọc `console.error`/`console.warn` — luôn gọi tiếp bản gốc
 *   với đúng đối số, nên đầu ra console không đổi — và nghe `window` `error` + `unhandledrejection`.
 *   Listener nằm trong module này (không đụng `lib/http.ts`).
 * - Ring buffer `MAX_CONSOLE_ENTRIES` dòng; mỗi dòng đã che (`redactText`) và cắt ≤ `MAX_MESSAGE_CHARS`
 *   TRƯỚC khi vào buffer.
 * - `collectContext(route)` trả object khoá snake_case = cột JSONB `context` phía server; JSON
 *   ≤ `MAX_CONTEXT_BYTES` (bỏ dòng console cũ nhất tới khi vừa).
 */
import { appBuildId } from "./buildInfo";
import { redactText, redactUrl } from "./redact";

export const MAX_CONSOLE_ENTRIES = 50;
export const MAX_MESSAGE_CHARS = 2000;
export const MAX_CONTEXT_BYTES = 64 * 1024;
/** Kẹp các trường chuỗi ngắn (url, route, user_agent, locale) để một trường không ăn hết ngân sách. */
export const MAX_FIELD_CHARS = 2000;

export type ConsoleLevel = "error" | "warn";

export interface ConsoleEntry {
  level: ConsoleLevel;
  message: string;
  /** ISO 8601 */
  at: string;
}

export interface FeedbackContext {
  url: string;
  route: string;
  timestamp: string;
  user_agent: string;
  viewport: { w: number; h: number };
  locale: string;
  app_build: string;
  console: ConsoleEntry[];
}

type ConsoleFn = (...args: unknown[]) => void;

interface Installed {
  error: ConsoleFn;
  warn: ConsoleFn;
  wrappedError: ConsoleFn;
  wrappedWarn: ConsoleFn;
  onError: (ev: ErrorEvent) => void;
  onRejection: (ev: PromiseRejectionEvent) => void;
}

let buffer: ConsoleEntry[] = [];
let installed: Installed | null = null;

/** Một nửa cặp surrogate đứng lẻ (chuỗi nguồn hỏng). */
const LONE_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g;

/**
 * Cắt `s` còn ≤ `max` đơn vị UTF-16 mà KHÔNG tách đôi cặp surrogate (emoji…), và luôn trả chuỗi
 * well-formed: surrogate lẻ có sẵn trong chuỗi nguồn ⇒ U+FFFD. Nếu để lại nửa cặp, server đọc lại
 * context (`utf8_bytes`) sẽ từ chối cả báo cáo (review pass 4, finding 2). Mọi chỗ cắt trong module
 * đi qua hàm này.
 */
export function clip(s: string, max: number): string {
  const well = s.replace(LONE_SURROGATE, "\uFFFD");
  if (well.length <= max) return well;
  const last = well.charCodeAt(max - 1);
  const end = last >= 0xd800 && last <= 0xdbff ? max - 1 : max;
  return well.slice(0, end);
}

function formatArg(arg: unknown): string {
  if (typeof arg === "string") return arg;
  if (arg instanceof Error) return `${arg.name}: ${arg.message}`;
  if (arg === undefined) return "undefined";
  if (typeof arg === "function") return "[function]";
  if (typeof arg === "object" && arg !== null) {
    try {
      return JSON.stringify(arg) ?? String(arg);
    } catch {
      return "[object]";
    }
  }
  return String(arg);
}

function formatArgs(args: unknown[]): string {
  return args.map(formatArg).join(" ");
}

/** Thêm một dòng (đã che + cắt) vào ring buffer. Không ném lỗi. */
export function recordEntry(level: ConsoleLevel, message: string): void {
  try {
    // Cắt trước để regex chạy trên chuỗi có biên, che, rồi cắt lại (thay thế có thể dài hơn gốc).
    const safe = clip(redactText(clip(message, MAX_MESSAGE_CHARS * 2)), MAX_MESSAGE_CHARS);
    buffer.push({ level, message: safe, at: new Date().toISOString() });
    if (buffer.length > MAX_CONSOLE_ENTRIES) buffer = buffer.slice(buffer.length - MAX_CONSOLE_ENTRIES);
  } catch {
    // chẩn đoán không được làm hỏng trang
  }
}

function errorEventMessage(ev: ErrorEvent): string {
  const where = ev.filename ? ` @ ${redactUrl(ev.filename)}:${ev.lineno ?? 0}:${ev.colno ?? 0}` : "";
  const msg = ev.error instanceof Error ? formatArg(ev.error) : ev.message || "error";
  return `${msg}${where}`;
}

export function installDiagnostics(): void {
  if (installed || typeof console === "undefined") return;
  const error = console.error as ConsoleFn;
  const warn = console.warn as ConsoleFn;
  const wrappedError: ConsoleFn = (...args) => {
    recordEntry("error", formatArgs(args));
    error.apply(console, args);
  };
  const wrappedWarn: ConsoleFn = (...args) => {
    recordEntry("warn", formatArgs(args));
    warn.apply(console, args);
  };
  const onError = (ev: ErrorEvent) => recordEntry("error", errorEventMessage(ev));
  const onRejection = (ev: PromiseRejectionEvent) =>
    recordEntry("error", `unhandledrejection: ${formatArg(ev.reason)}`);
  console.error = wrappedError;
  console.warn = wrappedWarn;
  if (typeof window !== "undefined") {
    window.addEventListener("error", onError);
    window.addEventListener("unhandledrejection", onRejection);
  }
  installed = { error, warn, wrappedError, wrappedWarn, onError, onRejection };
}

/** Gỡ bọc + listener và xoá buffer (widget gỡ / tính năng tắt, và test). Chỉ trả console gốc nếu chưa bị bên khác bọc tiếp. */
export function uninstallDiagnostics(): void {
  if (!installed) return;
  if (console.error === installed.wrappedError) console.error = installed.error;
  if (console.warn === installed.wrappedWarn) console.warn = installed.warn;
  if (typeof window !== "undefined") {
    window.removeEventListener("error", installed.onError);
    window.removeEventListener("unhandledrejection", installed.onRejection);
  }
  installed = null;
  buffer = [];
}

export function isDiagnosticsInstalled(): boolean {
  return installed !== null;
}

/** Bản sao buffer hiện tại (cũ ⇒ mới). */
export function consoleEntries(): ConsoleEntry[] {
  return buffer.map((e) => ({ ...e }));
}

function byteLength(s: string): number {
  return new TextEncoder().encode(s).length;
}

/** Kích thước byte UTF-8 của `JSON.stringify(ctx)` — đúng thứ được gửi trong trường `context`. */
export function contextBytes(ctx: FeedbackContext): number {
  return byteLength(JSON.stringify(ctx));
}

/** Gom ngữ cảnh đã che cho báo cáo; JSON ≤ `MAX_CONTEXT_BYTES`. `route` = đường dẫn router hiện tại. */
export function collectContext(route: string): FeedbackContext {
  const hasWindow = typeof window !== "undefined";
  const nav = typeof navigator !== "undefined" ? navigator : undefined;
  const docLang = typeof document !== "undefined" ? document.documentElement.lang : "";
  const ctx: FeedbackContext = {
    url: clip(redactUrl(hasWindow ? window.location.href : ""), MAX_FIELD_CHARS),
    route: clip(redactUrl(route ?? ""), MAX_FIELD_CHARS),
    timestamp: new Date().toISOString(),
    user_agent: clip(redactText(nav?.userAgent ?? ""), MAX_FIELD_CHARS),
    viewport: { w: hasWindow ? window.innerWidth : 0, h: hasWindow ? window.innerHeight : 0 },
    locale: clip(docLang || nav?.language || "", MAX_FIELD_CHARS),
    app_build: clip(appBuildId(), MAX_FIELD_CHARS),
    console: consoleEntries(),
  };
  // Bỏ dòng cũ nhất tới khi vừa ngân sách (các trường khác đã bị kẹp nên luôn vừa khi console rỗng).
  // ≤ 50 dòng × ≤ 2000 ký tự ⇒ đo lại mỗi vòng vẫn rẻ và chính xác.
  while (ctx.console.length > 0 && contextBytes(ctx) > MAX_CONTEXT_BYTES) ctx.console.shift();
  return ctx;
}
