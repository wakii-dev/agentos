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
 * Fail-loud / degrade-to-resolvable: thiếu khoá EN lúc chạy ⇒ hiện câu tiếng Việt
 * (không bao giờ chữ trống), đếm lại và cảnh báo một lần mỗi id khi dev; cổng
 * `check:i18n` chặn chuyện đó trước khi tới người dùng.
 */
import {
  createIntl,
  createIntlCache,
  defineMessages,
  type IntlShape,
  type MessageDescriptor,
} from "@formatjs/intl";
import { createElement, Fragment, type ReactElement, type ReactNode, useSyncExternalStore } from "react";
import { queryClient } from "@/lib/queryClient";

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
type Messages = Record<string, string>;

const cache = createIntlCache();
const loaded: Partial<Record<Locale, Messages>> = { vi: {} };
const warned = new Set<string>();
const listeners = new Set<() => void>();
let current: Locale = DEFAULT_LOCALE;
let intl: IntlShape<ReactNode> = build(DEFAULT_LOCALE);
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
        if (err.code === "MISSING_TRANSLATION") {
          const id = (err as { descriptor?: MessageDescriptor }).descriptor?.id ?? "?";
          if (!warned.has(id)) {
            warned.add(id);
            if (import.meta.env.DEV) console.warn(`[i18n] missing ${l} translation for "${id}" — showing the Vietnamese source`);
          }
          return;
        }
        // Lỗi cú pháp ICU / thiếu biến: fail-loud ở dev, câu vẫn hiện theo fallback của formatjs.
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

/** Dịch một descriptor thành chuỗi (dùng được ở cả bảng hằng số, aria-label, title…). */
export function t(msg: MessageDescriptor, values?: MessageValues): string {
  return String(intl.formatMessage(msg, values));
}

/**
 * Dịch câu có phần tử JSX: giá trị là element (`{name: <b>…</b>}`) hoặc thẻ rich text
 * (`"Bấm <link>đây</link>"` + `{link: (c) => <a>{c}</a>}`). Trả một Fragment — các mảnh
 * thành children nên React không đòi `key`.
 */
export function tNode(msg: MessageDescriptor, values: RichValues): ReactNode {
  const out = intl.formatMessage(msg, values as Record<string, ReactNode>);
  return Array.isArray(out) ? createElement(Fragment, null, ...out) : out;
}

/** Các id thiếu bản dịch đã gặp lúc chạy (chẩn đoán + test). */
export function missingTranslationIds(): readonly string[] {
  return [...warned];
}
