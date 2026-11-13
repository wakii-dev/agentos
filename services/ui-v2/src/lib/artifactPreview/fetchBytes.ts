/**
 * Lấy nội dung một file về trình duyệt để xem trước — cùng đường tải sẵn có: xin link ký sẵn qua
 * API có kiểm quyền + audit của nguồn (`PreviewSource.getUrl`: file kết quả
 * `/artifacts/{id}/download-url`, mẫu đã lưu `/workflows/…/download-url`), rồi đọc link đó.
 *
 * Link ký sẵn thuộc kho file (origin khác portal) nên GỬI KHÔNG KÈM cookie/credential
 * (`credentials: "omit"`) — chữ ký nằm trong URL; kho file phải cho phép origin của portal
 * (CORS GET). Chặn kích thước hai lớp: `Content-Length` (từ chối sớm) và đếm byte khi đọc
 * (phòng thiếu/khai sai header) — vượt `MAX_PREVIEW_BYTES` ⇒ `PreviewError("too_large")`.
 * Nguồn trả thẳng nội dung (`PreviewSource.getBlob`) đi qua typed client của nó; cùng ngưỡng.
 */
import { MAX_PREVIEW_BYTES, PreviewError } from "./kinds";
import type { PreviewSource } from "./source";

async function readCapped(response: Response, max: number): Promise<ArrayBuffer> {
  const reader = response.body?.getReader();
  if (!reader) {
    const whole = await response.arrayBuffer();
    if (whole.byteLength > max) throw new PreviewError("too_large");
    return whole;
  }
  const chunks: Uint8Array[] = [];
  let received = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    received += value.byteLength;
    if (received > max) {
      await reader.cancel().catch(() => undefined);
      throw new PreviewError("too_large");
    }
    chunks.push(value);
  }
  const out = new Uint8Array(received);
  let at = 0;
  for (const chunk of chunks) {
    out.set(chunk, at);
    at += chunk.byteLength;
  }
  return out.buffer;
}

export async function fetchPreviewBytes(
  source: PreviewSource,
  signal?: AbortSignal,
  max: number = MAX_PREVIEW_BYTES,
): Promise<ArrayBuffer> {
  if (source.getBlob) {
    let blob: Blob;
    try {
      blob = await source.getBlob(signal);
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new PreviewError("download_failed");
    }
    if (blob.size > max) throw new PreviewError("too_large");
    return blob.arrayBuffer();
  }
  const url = await source.getUrl();
  let response: Response;
  try {
    response = await fetch(url, { credentials: "omit", signal });
  } catch (error) {
    if (signal?.aborted) throw error;
    // Lỗi mạng/CORS của trình duyệt không cho biết chi tiết — gom về một mã để hướng dẫn tải về.
    throw new PreviewError("download_failed");
  }
  if (!response.ok) throw new PreviewError("download_failed", `HTTP ${response.status}`);
  const declared = Number(response.headers.get("content-length"));
  if (Number.isFinite(declared) && declared > max) {
    await response.body?.cancel().catch(() => undefined);
    throw new PreviewError("too_large");
  }
  return readCapped(response, max);
}
