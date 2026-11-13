/**
 * Bộ chữ tiếng Anh — gộp mọi `src/i18n/en/<area>.json` (phẳng `{id: "English"}`) thành
 * MỘT object. `lib/i18n.ts` nạp module này bằng một `import()` động ⇒ toàn bộ EN nằm
 * trong một chunk riêng, người dùng tiếng Việt không phải tải (spec ui-i18n-en R-10).
 * Mỗi nhóm trang ghi file của riêng nhóm — không sửa chung file.
 *
 * Đây là đường dev / vitest (khoá = id đọc được). Ở `vite build`, plugin `agentos-i18n-catalogs`
 * (`scripts/build-fe-i18n.mjs`) THAY nội dung module này bằng catalog en đã biên dịch sẵn sang AST,
 * khoá bằng cùng id băm với bundle (ADR-0100 "Build-time compilation") — JSON nguồn không vào bundle.
 */
import type { MessageFormatElement } from "@formatjs/icu-messageformat-parser";

const files = import.meta.glob<Record<string, string>>("./en/*.json", { eager: true, import: "default" });

function merge(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [path, messages] of Object.entries(files)) {
    for (const [id, text] of Object.entries(messages)) {
      // Cùng id ở hai file là lỗi dữ liệu (check:i18n cũng chặn) — fail-loud, không ghi đè im lặng.
      if (id in out) throw new Error(`i18n/en: duplicate id ${id} (${path})`);
      out[id] = text;
    }
  }
  return out;
}

export const EN_MESSAGES: Record<string, string> | Record<string, MessageFormatElement[]> = merge();
