/**
 * Chặn zip-bomb cho docx/xlsx (đều là zip): đọc thư mục trung tâm của zip (không giải nén gì)
 * và cộng dung lượng giải nén khai báo. Vượt ngưỡng, zip64 hoặc cấu trúc hỏng ⇒ ném
 * `PreviewError` trước khi đưa file cho thư viện đọc.
 */
import { MAX_UNZIPPED_BYTES, PreviewError } from "./kinds";

const EOCD_SIG = 0x06054b50;
const CENTRAL_SIG = 0x02014b50;
const ZIP64_MARK = 0xffffffff;

export function assertSafeZip(bytes: ArrayBuffer, maxUnzipped = MAX_UNZIPPED_BYTES): void {
  const view = new DataView(bytes);
  let eocd = -1;
  for (let i = bytes.byteLength - 22; i >= Math.max(0, bytes.byteLength - 22 - 0xffff); i--) {
    if (view.getUint32(i, true) === EOCD_SIG) {
      eocd = i;
      break;
    }
  }
  if (eocd < 0) throw new PreviewError("invalid_file");
  const entries = view.getUint16(eocd + 10, true);
  let offset = view.getUint32(eocd + 16, true);
  if (entries === 0xffff || offset === ZIP64_MARK) throw new PreviewError("unzip_too_large");
  let total = 0;
  for (let n = 0; n < entries; n++) {
    if (offset + 46 > bytes.byteLength || view.getUint32(offset, true) !== CENTRAL_SIG) {
      throw new PreviewError("invalid_file");
    }
    const size = view.getUint32(offset + 24, true);
    if (size === ZIP64_MARK) throw new PreviewError("unzip_too_large");
    total += size;
    if (total > maxUnzipped) throw new PreviewError("unzip_too_large");
    offset += 46 + view.getUint16(offset + 28, true) + view.getUint16(offset + 30, true)
      + view.getUint16(offset + 32, true);
  }
}
