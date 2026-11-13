/**
 * Một cổng cho mọi loại: tải file → đọc theo loại → mô hình để hộp thoại vẽ. Thư viện nặng
 * (mammoth, DOMPurify, read-excel-file) chỉ nạp khi thật sự xem loại tương ứng (dynamic import
 * trong từng bộ đọc); PDF do `PdfPreview` nạp pdf.js khi mở.
 */
import { fetchPreviewBytes } from "./fetchBytes";
import { imageMime, PreviewError, type PreviewKind } from "./kinds";
import { parseDocx, type DocxModel } from "./parseDocx";
import { parseCsv, parseXlsx, type SheetsModel } from "./parseSheets";
import type { PreviewSource } from "./source";

export interface PdfModel {
  kind: "pdf";
  bytes: ArrayBuffer;
}
/** Ảnh raster (R-4): byte + loại MIME để `ImagePreview` dựng `<img>` từ blob URL. */
export interface ImageModel {
  kind: "image";
  bytes: ArrayBuffer;
  mime: string;
}
export type PreviewModel = PdfModel | DocxModel | SheetsModel | ImageModel;

export async function loadPreview(
  source: PreviewSource,
  kind: PreviewKind,
  signal?: AbortSignal,
): Promise<PreviewModel> {
  const bytes = await fetchPreviewBytes(source, signal);
  switch (kind) {
    case "pdf":
      return { kind: "pdf", bytes };
    case "docx":
      return parseDocx(bytes);
    case "xlsx":
      return parseXlsx(bytes);
    case "csv":
      return parseCsv(bytes, source.name || "CSV");
    case "image": {
      const mime = imageMime(source.name, source.contentType);
      if (!mime) throw new PreviewError("invalid_file");
      return { kind: "image", bytes, mime };
    }
  }
}
