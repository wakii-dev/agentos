/**
 * M8 (+ M9) theo văn bản, văn bản AI xử lý kém nhất trước, phân trang (R-19, D-11).
 * Mở văn bản bằng router: `/kb-admin?tab=documents&doc=<id>` (tab Văn bản, tham số `doc`).
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbQualityFilters } from "@/lib/kbLifecycleTypes";
import { formatRatio, METRIC_INFO } from "@/lib/kbQualityLabels";
import { Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { configErrorMessage } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  topNote: { id: "kb.quality-document-list.top-note", defaultMessage: "Văn bản có tỷ lệ huỷ cao nhất ở trên cùng.", description: "Ghi chú sắp xếp" },
  loadError: { id: "kb.quality-document-list.load-error", defaultMessage: "Không tải được chỉ số theo văn bản.", description: "Lỗi" },
  empty: { id: "kb.quality-document-list.empty", defaultMessage: "Chưa có văn bản nào có FAQ đã quyết định.", description: "Rỗng" },
  caption: { id: "kb.quality-document-list.caption", defaultMessage: "Tỷ lệ huỷ và bổ sung thủ công theo văn bản", description: "Caption" },
  colDoc: { id: "kb.quality-document-list.col-doc", defaultMessage: "Văn bản", description: "Tiêu đề cột" },
  colDept: { id: "kb.quality-document-list.col-dept", defaultMessage: "Phòng ban", description: "Tiêu đề cột" },
  colM8: { id: "kb.quality-document-list.col-m8", defaultMessage: "M8 huỷ", description: "Tiêu đề cột" },
  colM9: { id: "kb.quality-document-list.col-m9", defaultMessage: "M9 thêm lẻ", description: "Tiêu đề cột" },
  pager: { id: "kb.quality-document-list.pager", defaultMessage: "Phân trang văn bản", description: "aria-label" },
  prev: { id: "kb.quality-document-list.prev", defaultMessage: "Trang trước", description: "Nút" },
  next: { id: "kb.quality-document-list.next", defaultMessage: "Trang sau", description: "Nút" },
});

export const QUALITY_DOC_PAGE = 20;

/** Đường dẫn mở một văn bản trên tab Văn bản. */
export function documentHref(documentId: number): string {
  return `/kb-admin${kbDocumentSearch(documentId)}`;
}

export function QualityDocumentList({ filters }: { filters: KbQualityFilters }) {
  const [offset, setOffset] = useState(0);
  const key = JSON.stringify(filters);
  const [lastKey, setLastKey] = useState(key);
  if (key !== lastKey) { setLastKey(key); setOffset(0); }

  const q = useQuery({
    queryKey: ["kb", "quality", "documents", filters, offset],
    queryFn: () => kbLifecycleApi.qualityDocuments({ ...filters, limit: QUALITY_DOC_PAGE, offset }),
  });
  const total = q.data?.total ?? 0;
  const items = q.data?.items ?? [];

  return (
    <Card>
      <section aria-labelledby="kb-quality-m8" className="flex flex-col gap-3">
        <div>
          {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- metric code M8, same in every language */}
          <h4 id="kb-quality-m8" className="text-sm font-semibold text-ink">M8 — {METRIC_INFO.M8.name}</h4>
          <p className="text-xs text-muted">{METRIC_INFO.M8.meaning} {t(MSG.topNote)}</p>
        </div>
        {q.isLoading && <Spinner />}
        {q.isError && <ErrorNote message={configErrorMessage(q.error, t(MSG.loadError))} />}
        {q.data && items.length === 0 && <p className="text-sm text-muted">{t(MSG.empty)}</p>}
        {items.length > 0 && (
          <div className="scrollbar-ui overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-3 py-2">{t(MSG.colDoc)}</th>
                  <th scope="col" className="px-3 py-2">{t(MSG.colDept)}</th>
                  <th scope="col" className="px-3 py-2">{t(MSG.colM8)}</th>
                  <th scope="col" className="px-3 py-2">{t(MSG.colM9)}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((d) => (
                  <tr key={d.document_id} className="border-t border-line">
                    <td className="px-3 py-2">
                      <Link className="font-medium text-accent hover:underline" to={documentHref(d.document_id)} data-i18n="user-content">
                        {d.display_code ? `${d.display_code} · ` : ""}{d.title}
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-muted">{d.department ?? "—"}</td>
                    <td className="px-3 py-2">
                      {formatRatio(d.M8)} <span className="text-xs text-muted">({d.M8.numerator}/{d.M8.denominator})</span>
                    </td>
                    <td className="px-3 py-2">
                      {formatRatio(d.M9)} <span className="text-xs text-muted">({d.M9.numerator}/{d.M9.denominator})</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {total > QUALITY_DOC_PAGE && (
          <nav className="flex items-center justify-between gap-2 text-sm" aria-label={t(MSG.pager)}>
            <span className="text-muted">
              {offset + 1}–{Math.min(offset + QUALITY_DOC_PAGE, total)} / {total}
            </span>
            <span className="flex gap-2">
              <Button variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - QUALITY_DOC_PAGE))}>
                {t(MSG.prev)}
              </Button>
              <Button variant="ghost" disabled={offset + QUALITY_DOC_PAGE >= total} onClick={() => setOffset(offset + QUALITY_DOC_PAGE)}>
                {t(MSG.next)}
              </Button>
            </span>
          </nav>
        )}
      </section>
    </Card>
  );
}
