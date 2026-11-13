/**
 * Bộ chữ tiếng Việt lúc chạy (spec ui-i18n-en Rev 2 / R-10, ADR-0100 "Build-time compilation").
 *
 * • Dev / vitest: rỗng — `t()` dùng chính `defaultMessage` của descriptor (nguồn đọc được).
 * • `vite build`: plugin `agentos-i18n-catalogs` (`scripts/build-fe-i18n.mjs`) THAY nội dung
 *   module này bằng catalog vi đã biên dịch sẵn sang AST, khoá bằng id băm — vì bundle không
 *   còn `defaultMessage`. `lib/i18n.ts` import tĩnh ⇒ có trước lần render đầu (không nháy id);
 *   `vite.config.ts` tách nó thành chunk riêng `i18n-vi` (tải song song, cache riêng).
 */
import type { MessageFormatElement } from "@formatjs/icu-messageformat-parser";

export const VI_MESSAGES: Record<string, string> | Record<string, MessageFormatElement[]> = {};
