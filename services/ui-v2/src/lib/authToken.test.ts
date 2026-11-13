/**
 * Bất biến B-P0-5: **không có token nào trong tầm với của JavaScript**.
 *
 * Hai lớp kiểm, cố ý khác nhau về bản chất:
 *   1. **fixture XSS runtime** — dựng lại đúng những gì một payload XSS đọc
 *      được (`localStorage`, `sessionStorage`, `document.cookie`) sau khi đăng
 *      nhập, rồi khẳng định không có gì dùng được ngoài trình duyệt.
 *   2. **cổng grep trên source** — đọc chính file nguồn của `src/` và chặn
 *      việc ai đó ghi token vào storage lần nữa. Lớp 1 chỉ bắt được cái mình
 *      nghĩ ra để thử; lớp 2 bắt cả cái chưa nghĩ ra (ADR-0068 §Tests yêu cầu
 *      đúng cổng grep này).
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { authToken, csrfToken, hasSessionHint, locale, LOCALE_KEY } from "@/lib/authToken";
import { setLocale } from "@/lib/i18n";

/** Những gì BFF trả về trình duyệt khi đăng nhập thành công. */
function simulateBffLoginCookies(): void {
  // Cookie phiên là `HttpOnly` ⇒ KHÔNG xuất hiện trong `document.cookie`.
  // jsdom không mô phỏng được HttpOnly, nên fixture mô hình hoá nó bằng cách
  // đơn giản là *không* đặt nó — giống hệt những gì JS của trang thấy thật.
  document.cookie = "agentos_csrf=CSRF_TOKEN_KHONG_PHAI_CREDENTIAL";
}

function clearCookies(): void {
  for (const part of document.cookie.split(";")) {
    const name = part.trim().split("=")[0];
    if (name) document.cookie = `${name}=; Max-Age=0`;
  }
}

/** Mọi thứ một payload XSS có thể đọc được từ trang. */
function xssHarvest(): string {
  const parts: string[] = [document.cookie];
  for (const storage of [localStorage, sessionStorage]) {
    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i);
      if (key === null) continue;
      parts.push(key, storage.getItem(key) ?? "");
    }
  }
  return parts.join("\n");
}

afterEach(() => {
  clearCookies();
  localStorage.clear();
  sessionStorage.clear();
});

describe("fixture XSS — sau khi đăng nhập, JS không lấy được credential", () => {
  it("không có bearer/JWT nào trong cookie JS đọc được, localStorage hay sessionStorage", () => {
    simulateBffLoginCookies();
    localStorage.setItem(LOCALE_KEY, "vi");

    const harvested = xssHarvest();

    // Không có JWT (ba đoạn base64 ngăn bởi dấu chấm).
    expect(harvested).not.toMatch(/eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}/);
    expect(harvested.toLowerCase()).not.toContain("bearer ");
    // Không có khoá nào mang nghĩa token/credential.
    expect(harvested).not.toMatch(/access_token|refresh_token|id_token/i);
    expect(harvested).not.toMatch(/agentops-v2\.token|agentos-v3\.token/); // naming-ignore: nêu tên khoá v2 để CHẶN nó
  });

  it("thứ duy nhất JS đọc được là token CSRF — và nó vô dụng nếu không có cookie phiên", () => {
    simulateBffLoginCookies();

    expect(csrfToken()).toBe("CSRF_TOKEN_KHONG_PHAI_CREDENTIAL");
    // CSRF token không gọi được core: nó chỉ chứng minh "request này đến từ
    // trang của ta", còn quyền đến từ cookie phiên HttpOnly mà JS không thấy.
    expect(document.cookie).not.toContain("agentos_session");
  });

  it("authToken() luôn trả null (shim @deprecated, không còn đường token)", () => {
    simulateBffLoginCookies();
    localStorage.setItem("agentops-v2.token", "TOKEN_CU_CON_SOT_LAI"); // naming-ignore: rác v2 cố ý, chứng minh FE không đọc nữa

    // Kể cả khi storage còn rác từ bản cũ, FE cũng không dùng nó nữa.
    expect(authToken()).toBeNull();
  });
});

describe("dấu hiệu phiên", () => {
  it("chưa đăng nhập ⇒ hasSessionHint() false", () => {
    expect(hasSessionHint()).toBe(false);
  });

  it("có cookie CSRF ⇒ hasSessionHint() true", () => {
    simulateBffLoginCookies();

    expect(hasSessionHint()).toBe(true);
  });

  it("đọc được cả cookie có tiền tố __Host-", () => {
    // jsdom (tough-cookie) từ chối đặt cookie `__Host-` khi thiếu Secure trên
    // http://localhost, nên stub getter thay vì chống lại cơ chế đó — điều cần
    // kiểm ở đây là THỨ TỰ ĐỌC TÊN của csrfToken(), không phải jsdom.
    const spy = vi
      .spyOn(document, "cookie", "get")
      .mockReturnValue("__Host-agentos_csrf=CSRF_HOST_PREFIX");

    expect(csrfToken()).toBe("CSRF_HOST_PREFIX");
    spy.mockRestore();
  });

  // ui-i18n-en T-1: locale do `lib/i18n.ts` sở hữu (một nguồn) — đổi qua `setLocale`,
  // không còn đọc thẳng localStorage mỗi lần gọi (ghi tay vào storage không đổi được UI).
  it("locale mặc định là vi và đi theo setLocale của lib/i18n", async () => {
    expect(locale()).toBe("vi");
    await setLocale("en");
    expect(locale()).toBe("en");
    expect(localStorage.getItem(LOCALE_KEY)).toBe("en");
    await setLocale("vi");
    expect(locale()).toBe("vi");
  });
});

describe("cổng grep trên source — không ai được ghi token vào storage lần nữa", () => {
  // `process.cwd()` = gốc package khi chạy `npm test` trong services/ui-v2.
  const SRC = join(process.cwd(), "src");

  function sourceFiles(dir: string): string[] {
    const out: string[] = [];
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        out.push(...sourceFiles(full));
        continue;
      }
      if (!/\.(ts|tsx)$/.test(entry.name)) continue;
      // File test được phép nhắc tới token để *khẳng định* là không có.
      if (/\.test\.(ts|tsx)$/.test(entry.name)) continue;
      out.push(full);
    }
    return out;
  }

  it("cổng grep thực sự quét được file (chống pass rỗng)", () => {
    // Một cổng grep quét 0 file thì luôn xanh — tệ hơn là không có cổng.
    expect(sourceFiles(SRC).length).toBeGreaterThan(50);
  });

  it("không file nguồn nào ghi token vào localStorage/sessionStorage", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const text = readFileSync(file, "utf8");
      for (const [index, line] of text.split("\n").entries()) {
        const touchesStorage = /(localStorage|sessionStorage)\s*\.\s*setItem/.test(line);
        if (touchesStorage && /token|bearer|credential|secret|password/i.test(line)) {
          offenders.push(`${file}:${index + 1}`);
        }
      }
    }

    expect(offenders).toEqual([]);
  });

  it("không file nguồn nào gắn header Authorization (BFF gắn ở phía server)", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const text = readFileSync(file, "utf8");
      for (const [index, line] of text.split("\n").entries()) {
        if (/^\s*(\/\/|\*)/.test(line)) continue; // bỏ dòng chú thích
        if (/Authorization['"\]]?\s*[:=]\s*`?Bearer/i.test(line)) {
          offenders.push(`${file}:${index + 1}`);
        }
      }
    }

    expect(offenders).toEqual([]);
  });
});
