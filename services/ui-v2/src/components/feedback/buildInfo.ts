/**
 * Mã bản build của FE (spec platform-feedback AD-7): tên tệp entry đã băm của Vite
 * (vd `index-AbC123.js`) đọc từ `<script type="module" src=".../assets/...">`.
 * Dev server không có `/assets/` ⇒ `"dev"`. Ghi vào `context.app_build`.
 */

export const DEV_BUILD_ID = "dev";

export function appBuildId(doc: Document | undefined = typeof document === "undefined" ? undefined : document): string {
  if (!doc) return DEV_BUILD_ID;
  const scripts = doc.querySelectorAll<HTMLScriptElement>('script[type="module"][src*="/assets/"]');
  for (const el of Array.from(scripts)) {
    const src = el.getAttribute("src") ?? "";
    // Bỏ query/fragment rồi lấy phần cuối đường dẫn.
    const name = src.split(/[?#]/, 1)[0].split("/").pop() ?? "";
    if (/^[\w.-]+\.m?js$/.test(name)) return name;
  }
  return DEV_BUILD_ID;
}
