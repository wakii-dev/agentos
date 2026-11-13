/**
 * Helper riêng của lane `kb-uat` (spec kb-faq-admin-restore **T-13**, R-11 · R-8 · R-9 · R-10).
 *
 * Lane này chạy bộ nghiệm thu nghiệp vụ `docs/guides/kb-uat-pack.html` phần tự động hoá
 * được, trên kind QUA INGRESS, đăng nhập bằng đúng ba vai HR của chuỗi duyệt (seed realm
 * `infra/keycloak/realm-export.json`, mật khẩu dev `demo` — `helpers/kb.ts::HR_USERS`).
 *
 * Ở đây chỉ có những thứ lane khác KHÔNG có: mốc `KBUAT…`, tệp PDF scan tổng hợp cho nhánh
 * OCR, và quét dọn dữ liệu do lane tạo. Đăng nhập / gọi API / mở tab dùng lại `helpers/kb.ts`.
 */
import type { Browser, Page } from "@playwright/test";
import { api } from "./kb";

/** Phiên đã lưu của 3 vai HR (`kb-uat-hr.setup.ts`) — `e2e/.auth/` bị gitignore. */
export const HR_AUTH_STATE = {
  operator: "e2e/.auth/hr.operator.json",
  lead: "e2e/.auth/hr.lead.json",
  approver: "e2e/.auth/hr.approver.json",
} as const;

/** Tiền tố mốc của lane — mọi văn bản lane tạo đều mang nó trong tiêu đề. */
export const UAT_PREFIX = "KBUAT";

export function uatMarker(): string {
  return `${UAT_PREFIX}${Date.now().toString(36).toUpperCase()}`;
}

/**
 * Lý do nhánh OCR không chạy được trên cụm này, hoặc `null` khi chạy được.
 *
 * `scripts/e2e-local.sh` (lane `kb_uat`) hỏi chính worker bằng quy tắc của sản phẩm
 * (`ai/image_fetch.can_deliver_image` trên URL ảnh trang OCR mà worker sẽ ký) và đặt
 * `E2E_KB_UAT_OCR=unavailable:<lý do>` khi ảnh trang không giao được cho model. Khi đó
 * test OCR được ghi là **skipped kèm lý do** — tức "Không kiểm được" — chứ KHÔNG bao giờ
 * là "passed". Không có biến này ⇒ nhánh OCR là bắt buộc và lỗi thì đỏ.
 */
export function ocrUnavailableReason(): string | null {
  const raw = process.env.E2E_KB_UAT_OCR ?? "";
  return raw.startsWith("unavailable") ? raw.replace(/^unavailable:?/, "").trim() || "unavailable" : null;
}

type UploadFile = { name: string; mimeType: string; buffer: Buffer };

/**
 * Bọc MỘT ảnh JPEG thành PDF một trang KHÔNG có lớp chữ (y như bản scan).
 *
 * Viết tay vì chỉ cần 5 object (catalog · pages · page · ảnh DCTDecode · nội dung vẽ
 * ảnh) — không kéo thêm thư viện vào lane. Offset trong bảng `xref` tính theo BYTE.
 */
export function jpegToPdf(jpeg: Buffer, widthPx: number, heightPx: number): Buffer {
  const W = 595;
  const H = Math.round((W * heightPx) / widthPx);
  const draw = Buffer.from(`q ${W} 0 0 ${H} 0 0 cm /Im0 Do Q\n`, "latin1");
  const parts: Buffer[] = [];
  const offsets: number[] = [];
  let size = 0;
  const push = (b: Buffer) => { parts.push(b); size += b.length; };
  const obj = (n: number, head: string, stream?: Buffer) => {
    offsets[n] = size;
    if (!stream) { push(Buffer.from(`${n} 0 obj\n${head}\nendobj\n`, "latin1")); return; }
    push(Buffer.from(`${n} 0 obj\n${head}\nstream\n`, "latin1"));
    push(stream);
    push(Buffer.from("\nendstream\nendobj\n", "latin1"));
  };
  push(Buffer.from("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", "latin1"));
  obj(1, "<< /Type /Catalog /Pages 2 0 R >>");
  obj(2, "<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
  obj(3, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] ` +
    "/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>");
  obj(4, `<< /Type /XObject /Subtype /Image /Width ${widthPx} /Height ${heightPx} ` +
    `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>`, jpeg);
  obj(5, `<< /Length ${draw.length} >>`, draw);
  const xrefAt = size;
  const rows = [1, 2, 3, 4, 5].map((n) => `${String(offsets[n]).padStart(10, "0")} 00000 n \n`);
  push(Buffer.from(`xref\n0 6\n0000000000 65535 f \n${rows.join("")}`, "latin1"));
  push(Buffer.from(`trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xrefAt}\n%%EOF\n`, "latin1"));
  return Buffer.concat(parts);
}

/**
 * Văn bản quy định TỔNG HỢP dạng ảnh chụp (không lấy nội dung HR thật): dựng trang bằng
 * trình duyệt rồi chụp JPEG ⇒ PDF chỉ có ảnh ⇒ ingest phải đi nhánh OCR → `ocr_review`.
 */
export async function scannedPolicyPdf(browser: Browser, m: string): Promise<UploadFile> {
  const width = 1190;
  const height = 1684;
  const page = await browser.newPage({ viewport: { width, height } });
  try {
    await page.setContent(`<!doctype html><html lang="vi"><body style="margin:0;background:#fff;
      font:34px/1.6 Arial,sans-serif;color:#000;padding:110px 120px">
      <h1 style="font-size:44px">QUY ĐỊNH THỬ NGHIỆM ${m}</h1>
      <p><b>Điều 1. Phụ cấp ca đêm.</b> Nhân viên làm ca đêm theo quy định ${m}
         được phụ cấp 88.000 đồng mỗi ca.</p>
      <p><b>Điều 2. Hỗ trợ đi lại.</b> Nhân viên đi công tác theo quy định ${m}
         được hỗ trợ 55.000 đồng mỗi ngày.</p>
      <p><b>Điều 3. Hiệu lực.</b> Quy định có hiệu lực kể từ ngày ký.</p>
    </body></html>`);
    const jpeg = await page.screenshot({ type: "jpeg", quality: 85, clip: { x: 0, y: 0, width, height } });
    return { name: `kbuat-scan-${m.toLowerCase()}.pdf`, mimeType: "application/pdf",
             buffer: jpegToPdf(jpeg, width, height) };
  } finally {
    await page.close();
  }
}

/** Văn bản Q&A đã soát ⇒ `faq_gen.qa_row_proposal` sinh FAQ TẤT ĐỊNH (không LLM). */
export function uatQaDoc(m: string): { file: UploadFile; question: string; answer: string } {
  const question = `Phu cap truc le theo quy dinh ${m} la bao nhieu?`;
  const answer = `Nhan vien truc le theo quy dinh ${m} duoc phu cap 145000 dong moi ngay.`;
  const body = [
    `# Quy dinh truc le ${m}`, "", `### Phu cap truc le ${m}`, "",
    `- Câu hỏi: ${question}`, `- Trả lời: ${answer}`, "",
  ].join("\n");
  return {
    file: { name: `kbuat-qa-${m.toLowerCase()}.md`, mimeType: "text/markdown",
            buffer: Buffer.from(body, "utf-8") },
    question, answer,
  };
}

interface DocRow { id: number; title: string; status: string; lifecycle_status?: string | null }

/** Trạng thái vòng đời KẾT THÚC (`_kb_vocab.DOC_LIFECYCLE_TERMINAL`) — văn bản đã rời kho. */
const LIFECYCLE_TERMINAL = ["ocr_rejected", "removed", "expired", "superseded", "replace_rejected"];

/** Văn bản của lane còn "sống": vòng đời chưa kết thúc, hoặc văn bản cũ chưa `archived`. */
export function laneDocLive(d: DocRow): boolean {
  return d.lifecycle_status ? !LIFECYCLE_TERMINAL.includes(d.lifecycle_status) : d.status !== "archived";
}

/** Id văn bản của lane theo mốc (poll tới khi dòng văn bản xuất hiện). */
export async function findDoc(page: Page, m: string): Promise<DocRow | null> {
  const r = await api<{ documents?: DocRow[] }>(
    page, "get", `/kb/documents?q=${encodeURIComponent(m)}&limit=20`);
  return (r.json?.documents ?? []).find((d) => d.title.includes(m)) ?? null;
}

/**
 * Gỡ MỘT văn bản lane qua đúng đường của sản phẩm: văn bản vòng đời ⇒ `POST …/remove`
 * (thao tác "Gỡ văn bản", lý do bắt buộc, `row_version` của lần đọc — v1 `PATCH {status}`
 * trả 409 `USE_LIFECYCLE_ROUTE`); văn bản cũ `ocr_review` ⇒ `POST …/ocr-review
 * {decision:"archived"}`; văn bản cũ khác ⇒ `PATCH {status:"archived"}`. Trả mã HTTP.
 */
export async function retireLaneDoc(page: Page, d: DocRow): Promise<number> {
  if (d.lifecycle_status) {
    const cur = await api<{ row_version: number }>(page, "get", `/kb/documents/${d.id}`);
    const res = await api(page, "post", `/kb/documents/${d.id}/remove`,
      { reason: "E2E dọn dữ liệu lane", row_version: cur.json.row_version });
    return res.status;
  }
  const res = d.status === "ocr_review"
    ? await api(page, "post", `/kb/documents/${d.id}/ocr-review`, { decision: "archived" })
    : await api(page, "patch", `/kb/documents/${d.id}`, { status: "archived" });
  return res.status;
}

/**
 * Dọn mọi văn bản lane đã tạo (kể cả lần chạy trước chết giữa chừng) bằng
 * {@link retireLaneDoc}. Trả về báo cáo từng dòng; KHÔNG nuốt lỗi — dòng nào HTTP ≠ 200
 * nằm trong `errors`.
 */
export async function archiveLaneDocs(page: Page): Promise<{ report: string[]; errors: string[] }> {
  const report: string[] = [];
  const errors: string[] = [];
  const r = await api<{ documents?: DocRow[] }>(
    page, "get", `/kb/documents?q=${UAT_PREFIX}&limit=200`);
  for (const d of r.json?.documents ?? []) {
    if (!d.title.includes(UAT_PREFIX) || !laneDocLive(d)) continue;
    const status = await retireLaneDoc(page, d);
    const line = `doc #${d.id} "${d.title}" ${d.lifecycle_status ?? d.status}→gỡ HTTP ${status}`;
    report.push(line);
    if (status !== 200) errors.push(line);
  }
  return { report, errors };
}
