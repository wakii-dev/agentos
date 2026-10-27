/**
 * Tab "Văn bản & FAQ" của màn Quản trị kho văn bản (spec kb-feedback-wave R-10 +
 * kb-doc-faq-lifecycle **R-20**): cây Văn bản → FAQ.
 *
 * Một chỗ duy nhất quyết định dữ liệu của tab:
 *  - Văn bản: lọc + phân trang ở BACKEND (`GET /kb/documents`: `DocumentFilters` + trục
 *    vòng đời `serverDocFilters`) nên `total` khớp bộ lọc đang áp. Mỗi dòng mang
 *    `faq_counts` + `allowed_actions` của server (không đọc FAQ để đếm).
 *  - FAQ: chỉ của văn bản ĐANG MỞ (`useDocTreeFaqs`); bộ lọc mức FAQ mở các văn bản có FAQ.
 *  - Liên kết sâu `?doc=<id>` (Cảnh báo, Chỉ số AI, cảnh báo trùng) mở thẳng màn chi
 *    tiết của văn bản đó; "Về danh sách" bỏ tham số. Tham số do `KbAdmin` giữ cùng `?tab=`.
 *  - "Quyền của tôi" (ADR-0097, chỉ đọc) ở đầu tab — nơi người duyệt nhìn trước tiên.
 * Thao tác vòng đời văn bản: nút gọn trên dòng + đầy đủ ở màn chi tiết; FAQ: từng dòng FAQ.
 */
import { useCallback, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import type { KbDocumentFilters } from "@/lib/kbDocTypes";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { DocumentDetailPanel } from "@/components/kb/DocumentDetailPanel";
import { DocumentFilters } from "@/components/kb/DocumentFilters";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { refreshAfterIngest } from "@/components/kb/kbIngestRefresh";
import { DocTree } from "@/components/kb/DocTree";
import { DocTreeFilters } from "@/components/kb/DocTreeFilters";
import {
  EMPTY_TREE_FILTER, docMatches, faqFilterActive, serverDocFilters, useDocTreeFaqs, type DocTreeFilter,
} from "@/components/kb/DocTreeState";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";
import { KB_DOC_PARAM } from "@/components/kb/DocLifecycleShared";
import { MyPermissionsCard } from "@/components/kb/MyPermissionsCard";

/** Số dòng mỗi trang — nhỏ hơn mặc định 100 của server để trang nhẹ và lật nhanh. */
const PAGE_SIZE = 25;

export function DocumentsTab() {
  const qc = useQueryClient();
  const [filters, setFilters] = useState<KbDocumentFilters>({ limit: PAGE_SIZE, offset: 0 });
  const [params, setParams] = useSearchParams();
  const docParam = Number(params.get(KB_DOC_PARAM));
  const openId = Number.isInteger(docParam) && docParam > 0 ? docParam : null;
  const setOpenId = (id: number | null) => setParams((prev) => {
    const next = new URLSearchParams(prev);
    if (id == null) next.delete(KB_DOC_PARAM); else next.set(KB_DOC_PARAM, String(id));
    return next;
  });
  /** Văn bản vừa xem chi tiết — về danh sách thì cuộn tới + tô nổi dòng đó. */
  const [lastOpen, setLastOpen] = useState<number | null>(null);
  const [tree, setTreeState] = useState<DocTreeFilter>(EMPTY_TREE_FILTER);
  const setTree = (next: DocTreeFilter) => {
    setTreeState(next);
    setFilters((f) => ({ ...f, offset: 0 }));
  };
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const [adding, setAdding] = useState<number | null | undefined>(undefined);
  const [editing, setEditing] = useState<KbFaq | null>(null);
  const [history, setHistory] = useState<{ id: number; code: string } | null>(null);

  const query: KbDocumentFilters = { ...filters, ...serverDocFilters(tree) };
  const page = useQuery({
    queryKey: ["kb", "documents", "page", query],
    queryFn: () => kbApi.listDocuments(query),
  });
  // Số văn bản có FAQ chờ CHÍNH người xem duyệt — `total` của cùng endpoint, 1 dòng.
  const mine = useQuery({
    queryKey: ["kb", "documents", "needs-my-review"],
    queryFn: () => kbApi.listDocuments({ needs_my_review: true, limit: 1 }),
    staleTime: 30_000,
  });
  const scopes = useQuery({ queryKey: ["kb", "scopes"], queryFn: () => kbApi.listScopes(true) });
  const categories = useQuery({
    queryKey: ["kb", "categories"],
    queryFn: () => kbApi.listCategories(),
  });

  // TD-0288: một lần nạp làm cũ cả FAQ + nhật ký cổng, không chỉ danh sách văn bản.
  const refresh = useCallback(() => refreshAfterIngest(qc), [qc]);

  const rows = useMemo(() => page.data?.documents ?? [], [page.data]);
  const total = page.data?.total ?? 0;
  const offset = page.data?.offset ?? 0;
  const activeCategories = (categories.data?.categories ?? []).filter((c) => c.status === "active");

  // FAQ chỉ tải cho văn bản đang mở; bộ lọc mức FAQ ⇒ mọi văn bản có FAQ của trang.
  const loadIds = faqFilterActive(tree)
    ? rows.filter((d) => docMatches(d, tree) && (d.faq_counts?.total ?? 0) > 0).map((d) => d.id)
    : rows.filter((d) => expanded.has(d.id)).map((d) => d.id);
  const faqMap = useDocTreeFaqs(loadIds);
  const shown = rows.filter((d) => docMatches(d, tree, faqMap.get(d.id)));
  const toggle = (id: number) => setExpanded((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  if (openId != null) {
    return (
      <DocumentDetailPanel
        documentId={openId}
        categories={activeCategories}
        onBack={() => { setLastOpen(openId); setOpenId(null); }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <MyPermissionsCard />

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

      <DocTreeFilters value={tree} onChange={setTree} mineCount={mine.data?.total} />

      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" className="px-3 py-1.5 text-xs"
          onClick={() => setExpanded(new Set(rows.map((d) => d.id)))}>Mở hết</Button>
        <Button variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => setExpanded(new Set())}>
          Thu gọn
        </Button>
        <Button className="ml-auto" onClick={() => setAdding(null)}>
          <Plus className="h-4 w-4" aria-hidden="true" /> Thêm FAQ
        </Button>
      </div>

      {page.isFetching && !page.isLoading && <Spinner label="Đang cập nhật danh sách…" />}
      {page.isLoading && <Spinner label="Đang tải danh sách văn bản…" />}
      {page.isError && (
        <ErrorNote message="Không tải được danh sách văn bản — có thể bạn thiếu quyền kb.admin." />
      )}
      {!page.isLoading && !page.isError && (
        <DocTree docs={shown} faqsOf={(id) => faqMap.get(id)} filter={tree} focusId={lastOpen}
          expanded={expanded} onToggle={toggle} onOpenDoc={(id) => setOpenId(id)}
          onAddFaq={(id) => setAdding(id)} onEdit={(_id, row) => setEditing(row)}
          onHistory={(row, code) => setHistory({ id: row.id, code })} />
      )}

      {adding !== undefined && (
        <FaqEditDialog faqId={null} defaultDocumentId={adding} onClose={() => setAdding(undefined)} />
      )}
      {editing && (
        <FaqEditDialog faqId={editing.id} allowedActions={editing.allowed_actions}
          onClose={() => setEditing(null)} />
      )}
      {history && (
        <FaqHistoryDialog faqId={history.id} code={history.code} onClose={() => setHistory(null)} />
      )}

      {total > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-xs text-muted">
            {total} văn bản khớp bộ lọc · đang xem {offset + 1}–{offset + rows.length}
            {shown.length !== rows.length ? ` · ${shown.length} sau bộ lọc trên trang` : ""}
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
