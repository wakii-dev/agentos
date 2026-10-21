/**
 * Tab "Văn bản" của màn Quản trị kho văn bản (spec kb-feedback-wave **R-10**).
 *
 * Một chỗ duy nhất quyết định query của kho văn bản: thanh lọc
 * (`DocumentFilters`) chỉ báo giá trị ra, bảng chỉ hiển thị, màn chi tiết đọc theo
 * id. Lọc + phân trang đều ở BACKEND (`GET /kb/documents`) nên `total` luôn khớp
 * bộ lọc đang áp — lọc ở FE trên một trang 100 dòng là cách nói sai sự thật.
 */
import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import type { KbDocumentFilters } from "@/lib/kbDocTypes";
import { Button, Spinner } from "@/components/ui";
import { DocumentDetailPanel } from "@/components/kb/DocumentDetailPanel";
import { DocumentFilters } from "@/components/kb/DocumentFilters";
import { DocumentsTable } from "@/components/kb/DocumentsTable";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { refreshAfterIngest } from "@/components/kb/kbIngestRefresh";

/** Số dòng mỗi trang — nhỏ hơn mặc định 100 của server để trang nhẹ và lật nhanh. */
const PAGE_SIZE = 25;

export function DocumentsTab() {
  const qc = useQueryClient();
  const [filters, setFilters] = useState<KbDocumentFilters>({ limit: PAGE_SIZE, offset: 0 });
  const [openId, setOpenId] = useState<number | null>(null);

  const page = useQuery({
    queryKey: ["kb", "documents", "page", filters],
    queryFn: () => kbApi.listDocuments(filters),
  });
  const scopes = useQuery({ queryKey: ["kb", "scopes"], queryFn: () => kbApi.listScopes(true) });
  const categories = useQuery({
    queryKey: ["kb", "categories"],
    queryFn: () => kbApi.listCategories(),
  });

  // TD-0288: một lần nạp làm cũ cả FAQ + nhật ký cổng, không chỉ danh sách văn bản.
  const refresh = useCallback(() => refreshAfterIngest(qc), [qc]);

  const rows = page.data?.documents ?? [];
  const total = page.data?.total ?? 0;
  const offset = page.data?.offset ?? 0;
  const activeCategories = (categories.data?.categories ?? []).filter((c) => c.status === "active");

  if (openId != null) {
    return (
      <DocumentDetailPanel
        documentId={openId}
        categories={activeCategories}
        onBack={() => setOpenId(null)}
      />
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <DocumentUploadForm
        scopes={(scopes.data ?? []).filter((s) => s.status === "active")}
        categories={activeCategories}
        onIngested={refresh}
      />

      <DocumentFilters
        value={filters}
        onChange={setFilters}
        scopes={(scopes.data ?? []).filter((s) => s.status === "active")}
        categories={activeCategories}
      />

      {page.isFetching && !page.isLoading && <Spinner label="Đang cập nhật danh sách…" />}

      <DocumentsTable
        documents={rows}
        loading={page.isLoading}
        error={page.error}
        onOpen={(id) => setOpenId(id)}
      />

      {total > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-xs text-muted">
            {total} văn bản khớp bộ lọc · đang xem {offset + 1}–{offset + rows.length}
          </p>
          <div className="ml-auto flex gap-2">
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              disabled={offset === 0}
              onClick={() => setFilters({ ...filters, offset: Math.max(0, offset - PAGE_SIZE) })}
              aria-label="Trang trước"
            >
              <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Trước
            </Button>
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              disabled={offset + rows.length >= total}
              onClick={() => setFilters({ ...filters, offset: offset + PAGE_SIZE })}
              aria-label="Trang sau"
            >
              Sau
              <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
