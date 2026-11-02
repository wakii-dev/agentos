/**
 * Một cổng cho mọi loại: tải file → đọc theo loại → mô hình để hộp thoại vẽ. Thư viện nặng
 * (mammoth, DOMPurify, read-excel-file) chỉ nạp khi thật sự xem loại tương ứng (dynamic import
 * trong từng bộ đọc); PDF do `PdfPreview` nạp pdf.js khi mở.
 */
import type { ArtifactRef } from "@/lib/teachRunResultApi";
import { fetchArtifactBytes } from "./fetchBytes";
import type { PreviewKind } from "./kinds";
import { parseDocx, type DocxModel } from "./parseDocx";
import { parseCsv, parseXlsx, type SheetsModel } from "./parseSheets";

export interface PdfModel {
  kind: "pdf";
  bytes: ArrayBuffer;
}
export type PreviewModel = PdfModel | DocxModel | SheetsModel;

export async function loadArtifactPreview(
  artifact: ArtifactRef,
  kind: PreviewKind,
  signal?: AbortSignal,
): Promise<PreviewModel> {
  const bytes = await fetchArtifactBytes(artifact, signal);
  switch (kind) {
    case "pdf":
      return { kind: "pdf", bytes };
    case "docx":
      return parseDocx(bytes);
    case "xlsx":
      return parseXlsx(bytes);
    case "csv":
      return parseCsv(bytes, artifact.name ?? "CSV");
  }
}
