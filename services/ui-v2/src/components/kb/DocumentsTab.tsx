/**
 * Tab "Văn bản" của màn Quản trị kho văn bản (spec kb-doc-faq-lifecycle v2 **R-49**, R-29,
 * R-30, R-48): danh sách văn bản PHẲNG.
 *
 *  - Lọc + phân trang ở BACKEND (`GET /kb/documents`, `DocumentFilters`) ⇒ `total` khớp bộ lọc.
 *  - Chip "Cần xử lý · n" (thay tab Cảnh báo, dùng `/kb/warnings`): bật ⇒ danh sách cảnh báo.
 *  - Liên kết sâu `?doc=<id>[&doc_view=info|source|content]` mở thẳng trang chi tiết và đúng
 *    tab con ("Đọc nội dung để duyệt OCR" ⇒ `content`). "Về danh sách" bỏ cả hai tham số.
 *  - Biểu mẫu tải lên ẩn với Quản trị chỉ xem (`admin_read_only`, D-15); ô danh mục chỉ có
 *    danh mục của phòng ban mà người xem có cấp (R-4, `uploadableCategories`); server vẫn chặn.
 */
import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbDocumentFilters } from "@/lib/kbDocTypes";
import { type DocView, KB_DOC_VIEW_PARAM, parseDocView, uploadableCategories } from "@/lib/kbDocLabels";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { DocumentDetailPanel } from "@/components/kb/DocumentDetailPanel";
import { DocumentFilters } from "@/components/kb/DocumentFilters";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { DocListTable } from "@/components/kb/DocListTable";
import { DocNeedsActionChip, DocNeedsActionList } from "@/components/kb/DocNeedsAction";
import { refreshAfterIngest } from "@/components/kb/kbIngestRefresh";
import { KB_DOC_PARAM } from "@/components/kb/DocLifecycleShared";
import { MyPermissionsCard } from "@/components/kb/MyPermissionsCard";

/** Số dòng mỗi trang — nhỏ hơn mặc định 100 của server để trang nhẹ và lật nhanh. */
const PAGE_SIZE = 25;

export function DocumentsTab() {
  const qc = useQueryClient();
  const [filters, setFilters] = useState<KbDocumentFilters>({ limit: PAGE_SIZE, offset: 0 });
  const [needsAction, setNeedsAction] = useState(false);
  const [params, setParams] = useSearchParams();
  const docParam = Number(params.get(KB_DOC_PARAM));
  const openId = Number.isInteger(docParam) && docParam > 0 ? docParam : null;
  const view = parseDocView(params.get(KB_DOC_VIEW_PARAM));
  const openDoc = (id: number | null, nextView?: DocView) => setParams((prev) => {
    const next = new URLSearchParams(prev);
    next.delete(KB_DOC_VIEW_PARAM);
    if (id == null) next.delete(KB_DOC_PARAM);
    else {
      next.set(KB_DOC_PARAM, String(id));
      if (nextView && nextView !== "info") next.set(KB_DOC_VIEW_PARAM, nextView);
    }
    return next;
  });
  /** Văn bản vừa xem chi tiết — về danh sách thì cuộn tới + tô nổi dòng đó. */
  const [lastOpen, setLastOpen] = useState<number | null>(null);

  const page = useQuery({
    queryKey: ["kb", "documents", "page", filters],
    queryFn: () => kbApi.listDocuments(filters),
  });
  const me = useQuery({
    queryKey: ["kb", "me", "permissions"],
    queryFn: () => kbLifecycleApi.myPermissions(),
    staleTime: 5 * 60_000,
  });
  const scopes = useQuery({ queryKey: ["kb", "scopes"], queryFn: () => kbApi.listScopes(true) });
  const categories = useQuery({ queryKey: ["kb", "categories"], queryFn: () => kbApi.listCategories() });

  // TD-0288: một lần nạp làm cũ cả FAQ + nhật ký cổng + cảnh báo, không chỉ danh sách văn bản.
  const refresh = useCallback(() => refreshAfterIngest(qc), [qc]);

  const rows = page.data?.documents ?? [];
  const total = page.data?.total ?? 0;
  const offset = page.data?.offset ?? 0;
  const activeCategories = (categories.data?.categories ?? []).filter((c) => c.status === "active");
  const activeScopes = (scopes.data ?? []).filter((s) => s.status === "active");

  if (openId != null) {
    return (
      <DocumentDetailPanel
        documentId={openId}
        categories={activeCategories}
        view={view}
        onView={(v) => openDoc(openId, v)}
        onBack={() => { setLastOpen(openId); openDoc(null); }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <MyPermissionsCard />

      {!me.data?.admin_read_only && (
        <DocumentUploadForm scopes={activeScopes} categories={uploadableCategories(activeCategories, me.data)}
          onIngested={refresh} />
      )}

      <DocumentFilters value={filters} onChange={setFilters} scopes={activeScopes} categories={activeCategories} />

      <div className="flex flex-wrap items-center gap-3">
        <DocNeedsActionChip on={needsAction} onToggle={() => setNeedsAction((v) => !v)} />
        {!needsAction && page.data && <span className="text-xs text-muted">{total} văn bản</span>}
      </div>

      {needsAction ? <DocNeedsActionList /> : (
        <>
          {page.isFetching && !page.isLoading && <Spinner label="Đang cập nhật danh sách…" />}
          {page.isLoading && <Spinner label="Đang tải danh sách văn bản…" />}
          {page.isError && (
            <ErrorNote message="Không tải được danh sách văn bản — có thể bạn thiếu quyền kb.admin." />
          )}
          {!page.isLoading && !page.isError && (
            <DocListTable docs={rows} focusId={lastOpen} onOpen={(id, v) => openDoc(id, v)} />
          )}
          {total > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-xs text-muted">
                {total} văn bản khớp bộ lọc · đang xem {offset + 1}–{offset + rows.length}
              </p>
              <div className="ml-auto flex gap-2">
                <Button variant="ghost" className="px-3 py-1.5 text-xs" disabled={offset === 0}
                  onClick={() => setFilters({ ...filters, offset: Math.max(0, offset - PAGE_SIZE) })}
                  aria-label="Trang trước">
                  <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" /> Trước
                </Button>
                <Button variant="ghost" className="px-3 py-1.5 text-xs" disabled={offset + rows.length >= total}
                  onClick={() => setFilters({ ...filters, offset: offset + PAGE_SIZE })}
                  aria-label="Trang sau">
                  Sau <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
