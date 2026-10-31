/**
 * Bộ dịch DÙNG CHUNG của Portal (spec ui-i18n-en T-1, ADR-0100).
 *
 * Một instance `createIntl` (@formatjs/intl) cho cả app, KHÔNG `<IntlProvider>`:
 *   • bảng nhãn ngoài React (`lib/nav.ts`, `lib/*Labels.ts`, lỗi trong `lib/*Api.ts`)
 *     gọi được `t()` mà không cần hook;
 *   • test render component trực tiếp, không bọc provider — mặc định `vi` nên chạy
 *     nguyên trạng (R-7).
 *
 * Tiếng Việt là bản gốc: chính `defaultMessage` của descriptor. Tiếng Anh là bản dịch
 * ở `src/i18n/en/<area>.json`, gộp thành MỘT chunk riêng và chỉ tải khi chọn `en`
 * (R-10). Locale là state của module này — nguồn DUY NHẤT; `authToken.locale()`
 * (header `Accept-Language`) đọc từ đây.
 *
 * Bản build (Rev 2, ADR-0100 "Build-time compilation"): descriptor trong bundle chỉ còn id
 * băm (không `defaultMessage`/`description`); catalog vi (`@/i18n/viMessages`, import tĩnh ⇒
 * có trước lần render đầu) và en (`@/i18n/enMessages`, `import()` khi chọn) là AST biên dịch
 * sẵn, nên runtime không cần parser ICU. Dev/vitest chạy nguồn đọc được (vi = `defaultMessage`).
 *
 * Fail-loud / degrade-to-resolvable khi thiếu khoá lúc chạy (cổng `check:i18n` + bước build
 * chặn trước): dev/test ⇒ `console.error` một lần mỗi id và HIỆN id (lộ ngay khi test); prod ⇒
 * hiện câu tiếng Việt (không chữ trống, không id), đếm (`missingTranslationCount`) và
 * `console.warn` một lần mỗi id.
 */
import {
  createIntl,
  createIntlCache,
  defineMessages,
  type IntlShape,
  type MessageDescriptor,
} from "@formatjs/intl";
import { createElement, Fragment, type ReactElement, type ReactNode, useSyncExternalStore } from "react";
import type { MessageFormatElement } from "@formatjs/icu-messageformat-parser";
import { queryClient } from "@/lib/queryClient";
import { VI_MESSAGES } from "@/i18n/viMessages";

export { defineMessages };
export type { MessageDescriptor };

export const LOCALES = ["vi", "en"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "vi";

/** Khoá localStorage giữ lựa chọn — một tuỳ chọn hiển thị, không phải bí mật. */
export const LOCALE_KEY = "agentos-v3.locale";

/** Thẻ BCP 47 cho `Intl.*`: `en-GB` để vẫn hiện ngày/tháng/năm, 24 giờ (OQ-4). */
export const INTL_TAG: Readonly<Record<Locale, string>> = { vi: "vi-VN", en: "en-GB" };

type Primitive = string | number | boolean | null | undefined | Date;
export type MessageValues = Record<string, Primitive>;
export type RichValues = Record<string, Primitive | ReactElement | ((chunks: ReactNode[]) => ReactNode)>;
/** Nguồn (dev/test): chuỗi ICU; bản build: AST biên dịch sẵn (mảng theo build id). */
type Messages = Record<string, string> | Record<string, MessageFormatElement[]>;

const cache = createIntlCache();
const loaded: Partial<Record<Locale, Messages>> = { vi: VI_MESSAGES };
const warned = new Set<string>();
let missingCount = 0;
const listeners = new Set<() => void>();
let current: Locale = DEFAULT_LOCALE;
const viIntl: IntlShape<ReactNode> = build(DEFAULT_LOCALE);
let intl: IntlShape<ReactNode> = viIntl;
let pending = 0;

function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && (LOCALES as readonly string[]).includes(value);
}

function build(l: Locale): IntlShape<ReactNode> {
  return createIntl<ReactNode>(
    {
      locale: INTL_TAG[l],
      defaultLocale: INTL_TAG[DEFAULT_LOCALE],
      messages: loaded[l] ?? {},
      onError: (err) => {
        // Thiếu khoá đã được `format()` xử lý trước khi gọi formatjs; còn lại là lỗi cú pháp ICU /
        // thiếu biến: fail-loud, câu vẫn hiện theo fallback của formatjs.
        console.error("[i18n]", err);
      },
    },
    cache,
  );
}

/** Đọc/ghi storage phòng thủ: không có `localStorage` (SSR, chế độ riêng tư) vẫn chạy. */
function readStored(): Locale | null {
  try {
    const raw = globalThis.localStorage?.getItem(LOCALE_KEY);
    return isLocale(raw) ? raw : null;
  } catch {
    return null;
  }
}

function writeStored(l: Locale): void {
  try {
    globalThis.localStorage?.setItem(LOCALE_KEY, l);
  } catch {
    // Không lưu được thì vẫn đổi trong phiên hiện tại — không làm trắng màn hình.
  }
}

function applyHtmlLang(l: Locale): void {
  if (typeof document !== "undefined") document.documentElement.lang = l;
}

/** Gộp mọi `src/i18n/en/*.json` — một `import()` ⇒ một chunk riêng (R-10). */
async function loadMessages(l: Locale): Promise<Messages> {
  const ready = loaded[l];
  if (ready) return ready;
  const mod = await import("@/i18n/enMessages");
  loaded.en = mod.EN_MESSAGES;
  return mod.EN_MESSAGES;
}

/** Ngôn ngữ đang hiển thị (đã nạp xong bộ chữ). */
export function currentLocale(): Locale {
  return current;
}

/** Hook: component vẽ lại khi đổi ngôn ngữ (useSyncExternalStore). */
export function useLocale(): Locale {
  return useSyncExternalStore(subscribe, currentLocale, currentLocale);
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * Đổi ngôn ngữ, có hiệu lực ngay: nạp bộ chữ (lần đầu), dựng lại intl, lưu lựa chọn,
 * đổi `<html lang>`, báo cho `useLocale()`, rồi làm mới mọi query để gọi lại với
 * `Accept-Language` mới (R-2). Nạp bộ chữ lỗi ⇒ ném lỗi, locale giữ nguyên.
 * Gọi chồng nhau ⇒ lần gọi sau cùng thắng.
 */
export async function setLocale(l: Locale): Promise<void> {
  if (!isLocale(l)) throw new Error(`setLocale: unsupported locale ${String(l)}`);
  const ticket = ++pending;
  await loadMessages(l);
  if (ticket !== pending) return;
  writeStored(l);
  if (l === current) return;
  current = l;
  intl = build(l);
  applyHtmlLang(l);
  for (const listener of [...listeners]) listener();
  void queryClient.invalidateQueries();
}

/**
 * Khôi phục lựa chọn đã lưu trước lần render đầu (main.tsx) — để màn đầu tiên và
 * request đầu tiên đã đúng ngôn ngữ. Lỗi nạp bộ chữ ⇒ ở lại `vi` và ghi lỗi.
 */
export async function initLocale(): Promise<void> {
  applyHtmlLang(current);
  const stored = readStored();
  if (!stored || stored === current) return;
  try {
    await setLocale(stored);
  } catch (err) {
    console.error("[i18n] could not load the stored locale, staying on vi", err);
  }
}

/** Khoá có trong bộ chữ của `l` không (vi ở dev/test: `defaultMessage` của nguồn là bản gốc). */
function has(msg: MessageDescriptor, l: Locale): boolean {
  const id = msg.id;
  if (id !== undefined && id in (loaded[l] ?? {})) return true;
  return l === DEFAULT_LOCALE && msg.defaultMessage !== undefined;
}

/**
 * Chọn bộ dịch cho một descriptor: bình thường là `intl` hiện tại. Thiếu khoá ⇒ ghi nhận rồi
 * dev/test trả `null` (người gọi hiện id), prod rơi về tiếng Việt (hoặc id nếu cả vi cũng thiếu).
 */
function pick(msg: MessageDescriptor): IntlShape<ReactNode> | null {
  if (has(msg, current)) return intl;
  const id = msg.id ?? "?";
  missingCount += 1;
  const first = !warned.has(id);
  warned.add(id);
  if (import.meta.env.DEV) {
    if (first) console.error(`[i18n] missing ${current} message "${id}"`);
    return null;
  }
  if (first) console.warn(`[i18n] missing ${current} message "${id}" — showing the Vietnamese text`);
  return current !== DEFAULT_LOCALE && has(msg, DEFAULT_LOCALE) ? viIntl : null;
}

/** Dịch một descriptor thành chuỗi (dùng được ở cả bảng hằng số, aria-label, title…). */
export function t(msg: MessageDescriptor, values?: MessageValues): string {
  const use = pick(msg);
  return use ? String(use.formatMessage(msg, values)) : (msg.id ?? "?");
}

/**
 * Dịch câu có phần tử JSX: giá trị là element (`{name: <b>…</b>}`) hoặc thẻ rich text
 * (`"Bấm <link>đây</link>"` + `{link: (c) => <a>{c}</a>}`). Trả một Fragment — các mảnh
 * thành children nên React không đòi `key`.
 */
export function tNode(msg: MessageDescriptor, values: RichValues): ReactNode {
  const use = pick(msg);
  if (!use) return msg.id ?? "?";
  const out = use.formatMessage(msg, values as Record<string, ReactNode>);
  return Array.isArray(out) ? createElement(Fragment, null, ...out) : out;
}

/** Các id thiếu bản dịch đã gặp lúc chạy (chẩn đoán + test). */
export function missingTranslationIds(): readonly string[] {
  return [...warned];
}

/** Số lần đã phải dùng fallback vì thiếu khoá (quan sát được ở prod). */
export function missingTranslationCount(): number {
  return missingCount;
}
