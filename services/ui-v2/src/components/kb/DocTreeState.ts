/**
 * FAQ của một văn bản, đọc theo văn bản (spec kb-doc-faq-lifecycle R-2, v2 R-49).
 *
 * v2: tab Văn bản không còn cây Văn bản → FAQ (danh sách phẳng; FAQ nhóm theo văn bản ở tab
 * FAQ, R-50). Còn lại đúng phần đọc FAQ của văn bản cho trang chi tiết (`DocDetailStats` —
 * cấp huỷ và nguồn sinh chỉ có trên từng dòng FAQ). Trạng thái là của server (`review_state`).
 */
import { useQueries } from "@tanstack/react-query";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";

/** Trần FAQ đọc cho MỘT văn bản (backend kẹp `limit` ≤ 500). */
export const FAQ_PER_DOC = 500;

export interface DocFaqs {
  rows: KbFaq[];
  loading: boolean;
  error: unknown;
  /** Văn bản có nhiều FAQ hơn trần đọc — danh sách là CHƯA ĐỦ. */
  truncated: boolean;
}

/** Khoá truy vấn FAQ của một văn bản (nằm dưới `["kb","faq"]` nên mọi lần ghi FAQ làm tươi nó). */
export const docFaqKey = (documentId: number) =>
  ["kb", "faq", "list", { document_id: documentId, limit: FAQ_PER_DOC }] as const;

export function useDocTreeFaqs(documentIds: number[]): Map<number, DocFaqs> {
  const results = useQueries({
    queries: documentIds.map((id) => ({
      queryKey: docFaqKey(id),
      queryFn: () => kbFaqApi.listFaq({ document_id: id, limit: FAQ_PER_DOC }),
    })),
  });
  const out = new Map<number, DocFaqs>();
  documentIds.forEach((id, i) => {
    const r = results[i];
    const rows = r?.data?.faq ?? [];
    out.set(id, {
      rows, loading: !!r?.isLoading, error: r?.error ?? null,
      truncated: rows.length >= FAQ_PER_DOC,
    });
  });
  return out;
}
