/**
 * Tên file asset khi `vite build` (rollupOptions.output.assetFileNames).
 *
 * Vì sao: worker của pdf.js (`pdf.worker.min.mjs`, nạp bằng `?url` ở PdfPreview) là asset đuôi
 * `.mjs`. nginx trong image ui-v2 không có `types { text/javascript mjs; }` nên trả
 * `application/octet-stream`; trình duyệt từ chối nạp module script ⇒ pdf.js rơi về "fake worker"
 * rồi cũng thất bại ⇒ popup báo "File bị hỏng" với MỌI PDF (#1749). Xuất mọi asset `.mjs` ra đuôi
 * `.js` thì server trả `text/javascript` mà không phụ thuộc cấu hình hạ tầng. Worker pdf.js vẫn
 * là ES module (`new Worker(url, { type: "module" })`), nên đuôi `.js` nạp bình thường.
 */
export function assetFileNames(info: { names?: readonly string[]; name?: string }): string {
  const names = info.names ?? (info.name ? [info.name] : []);
  return names.some((n) => n.endsWith(".mjs"))
    ? "assets/[name]-[hash].js"
    : "assets/[name]-[hash][extname]";
}
