/**
 * Tab "FAQ" v2 (spec kb-doc-faq-lifecycle **R-50**, R-27, R-34; mockup §7):
 *  - bộ lọc ở trên (`FaqFilters`);
 *  - tab con Cấp 1 / Cấp 2 / Tất cả có số đếm, nhãn vai theo phòng ban (`FaqSubTabs`);
 *  - nhóm theo văn bản gốc, "+ Thêm FAQ vào văn bản này", thu gọn / mở (`FaqGroupTable`);
 *  - "Cách hỏi cùng ý" 3 câu + "+n câu nữa"; giữ duyệt nhanh trên danh sách.
 *
 * Bỏ khỏi tab: hàng chờ theo bước kiểu cũ (`FaqApprovalBar` — tab con thay), dải "FAQ sửa
 * tay chờ xem lại" (cơ chế "nguồn đổi → chờ xem lại" đã bỏ, R-34), trạng thái cũ trong ô lọc.
 *
 * **Nút của một hàng đến TỪ SERVER** (`allowed_actions`): màn render đúng tập đó. Số đếm
 * tab con và danh sách dùng CHUNG một tập hàng đã lọc, nên không lệch nhau.
 */
import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus, Upload } from "lucide-react";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import {
  DEFAULT_FAQ_STATE_FILTER, FAQ_PAGE_LIMIT, type FaqViewFilters, groupByDocument, inSubTab, matchesViewFilters,
  overSlaIds, serverFaqFilters,
} from "@/lib/kbFaqFilters";
import { type FaqSubTab, roleLabelsFor } from "@/lib/kbFaqLabels";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { FaqFilters } from "@/components/kb/FaqFilters";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";
import { FaqSubTabs } from "@/components/kb/FaqSubTabs";
import { FaqGroupTable } from "@/components/kb/FaqGroupTable";
import { FaqImportDialog } from "@/components/kb/FaqImportDialog";
import { useFaqRefresh } from "@/components/kb/FaqGateFlow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  readOnly: { id: "kb.faq-tab.read-only", defaultMessage: "Chỉ xem", description: "Badge: quản trị chỉ xem" },
  add: { id: "kb.faq-tab.add", defaultMessage: "Thêm FAQ", description: "Nút thêm FAQ" },
  importFile: { id: "kb.faq-tab.import-file", defaultMessage: "Nhập từ tệp", description: "Nút nhập nhiều FAQ từ tệp Excel/CSV" },
  capped: { id: "kb.faq-tab.capped", defaultMessage: "Đang xem {n} FAQ cập nhật gần nhất — số đếm và nhóm chỉ tính trên chúng. Thu hẹp bằng từ khoá, văn bản hoặc danh mục để xem đủ.", description: "Cảnh báo danh sách bị cắt ở trần; {n} = trần" },
  loading: { id: "kb.faq-tab.loading", defaultMessage: "Đang tải FAQ…", description: "Spinner tải FAQ" },
  loadError: { id: "kb.faq-tab.load-error", defaultMessage: "Không tải được danh sách FAQ — có thể bạn thiếu quyền kb.admin.", description: "Lỗi tải FAQ" },
  slaError: { id: "kb.faq-tab.sla-error", defaultMessage: "Không tải được danh sách FAQ quá hạn duyệt.", description: "Lỗi tải FAQ quá hạn" },
  emptyTitle: { id: "kb.faq-tab.empty-title", defaultMessage: "Không có FAQ nào trong hàng chờ này khớp bộ lọc", description: "Tiêu đề trạng thái rỗng" },
  emptyHint: { id: "kb.faq-tab.empty-hint", defaultMessage: "FAQ được AI sinh sau khi văn bản xử lý xong, rồi qua duyệt Cấp 1 / Cấp 2. Bạn cũng có thể thêm FAQ lẻ.", description: "Gợi ý trạng thái rỗng" },
});

type Editing = { id: number | null; row?: KbFaq; documentId?: number };

export function FaqTab() {
  const [filters, setFilters] = useState<FaqViewFilters>({ state: DEFAULT_FAQ_STATE_FILTER });
  const [picked, setPicked] = useState<FaqSubTab | null>(null);
  const [editing, setEditing] = useState<Editing | undefined>(undefined);
  const [history, setHistory] = useState<{ id: number; code: string } | null>(null);
  // Hộp thoại nhập từ tệp: `{}` = mở không đặt sẵn văn bản; `{ documentId }` = mở từ dòng nhóm.
  const [importing, setImporting] = useState<{ documentId?: number } | undefined>(undefined);
  const refreshFaq = useFaqRefresh();

  const server = serverFaqFilters(filters);
  const list = useQuery({
    queryKey: ["kb", "faq", "list", server],
    queryFn: () => kbFaqApi.listFaq(server), placeholderData: keepPreviousData,
  });
  const categories = useQuery({ queryKey: ["kb", "categories"], queryFn: () => kbApi.listCategories() });
  const perms = useQuery({ queryKey: ["kb", "me", "permissions"], queryFn: () => kbLifecycleApi.myPermissions() });
  const settings = useQuery({
    queryKey: ["kb", "lifecycle-config", "settings"],
    queryFn: () => kbLifecycleApi.listLifecycleSettings(), retry: false,
  });
  const reasons = useQuery({
    queryKey: ["kb", "admin", "cancel-reasons"],
    queryFn: () => kbLifecycleApi.listCancelReasons(), staleTime: 60_000,
  });
  // R-32 — chỉ đọc khi người dùng bật lọc "Quá hạn duyệt".
  const overSla = useQuery({
    queryKey: ["kb", "warnings", "list", "faq_over_sla"],
    queryFn: () => kbLifecycleApi.listWarnings({ kind: ["faq_over_sla"] }),
    enabled: !!filters.over_sla,
  });

  const departments = useMemo(
    () => [...new Set((perms.data?.departments ?? []).map((d) => d.department))],
    [perms.data],
  );
  const viewerLabels = roleLabelsFor(settings.data?.settings, departments.length === 1 ? departments[0] : null);
  const labelsFor = (department: string | null) => roleLabelsFor(settings.data?.settings, department);
  const levels = (perms.data?.departments ?? []).map((d) => d.level);
  // Mặc định: tab con của việc người xem làm (Cấp 2 → c2, Cấp 1 → c1); Quản trị → Tất cả.
  const defaultSub: FaqSubTab = levels.includes("lead") ? "c2" : levels.includes("author") ? "c1" : "all";
  const sub = picked ?? defaultSub;
  const readOnly = perms.data?.admin_read_only === true;

  const filtered = useMemo(() => {
    const slaIds = overSlaIds(overSla.data?.items);
    return (list.data?.faq ?? []).filter((r) => matchesViewFilters(r, filters, slaIds));
  }, [list.data, filters, overSla.data]);
  const counts = useMemo(() => ({
    c1: filtered.filter((r) => inSubTab("c1", r)).length,
    c2: filtered.filter((r) => inSubTab("c2", r)).length,
    all: filtered.length,
  }), [filtered]);
  const groups = useMemo(() => groupByDocument(filtered.filter((r) => inSubTab(sub, r))), [filtered, sub]);

  const edit = (id: number, row?: KbFaq) => setEditing({ id, row: row ?? filtered.find((r) => r.id === id) });
  const waitingSla = !!filters.over_sla && overSla.isLoading;
  // Đổi bộ lọc ⇒ hàng cũ còn hiện trong lúc tải lại; chưa có câu trả lời thì chưa nói "không có FAQ".
  const loadingList = list.isLoading || list.isPlaceholderData;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4">
        <FaqFilters
          value={filters}
          onChange={setFilters}
          categories={(categories.data?.categories ?? []).filter((c) => c.status === "active")}
          cancelReasons={(reasons.data?.reasons ?? []).filter((r) => r.status === "active")}
          roleLabels={viewerLabels}
        />
        <div className="flex">
          {readOnly ? (
            <Badge className="ml-auto bg-line-soft text-muted">{t(MSG.readOnly)}</Badge>
          ) : (
            <div className="ml-auto flex items-center gap-2">
              <Button variant="ghost" onClick={() => setImporting({})}>
                <Upload className="h-4 w-4" aria-hidden="true" /> {t(MSG.importFile)}
              </Button>
              <Button onClick={() => setEditing({ id: null })}>
                <Plus className="h-4 w-4" aria-hidden="true" /> {t(MSG.add)}
              </Button>
            </div>
          )}
        </div>
      </div>

      <FaqSubTabs value={sub} onChange={setPicked} counts={counts} labels={viewerLabels} />
      {(list.data?.truncated ?? (list.data?.faq.length ?? 0) >= FAQ_PAGE_LIMIT) && (
        <p className="text-xs text-status-warn" role="status" data-testid="faq-list-capped">
          {t(MSG.capped, { n: list.data?.faq.length ?? 0 })}
        </p>
      )}

      {editing !== undefined && (
        <FaqEditDialog faqId={editing.id} allowedActions={editing.row?.allowed_actions}
          defaultDocumentId={editing.documentId} onClose={() => setEditing(undefined)} />
      )}
      {importing !== undefined && (
        <FaqImportDialog defaultDocumentId={importing.documentId} onImported={refreshFaq}
          onClose={() => setImporting(undefined)} />
      )}
      {history && (
        <FaqHistoryDialog faqId={history.id} code={history.code} onClose={() => setHistory(null)} />
      )}

      {(loadingList || waitingSla) && <Spinner label={t(MSG.loading)} />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, t(MSG.loadError))} />
      )}
      {overSla.isError && (
        <ErrorNote message={faqErrorMessage(overSla.error, t(MSG.slaError))} />
      )}

      <div role="tabpanel" aria-labelledby={`faq-sub-${sub}`}>
        {!loadingList && !list.isError && !waitingSla && groups.length === 0 && (
          <EmptyState
            title={t(MSG.emptyTitle)}
            hint={t(MSG.emptyHint)}
          />
        )}
        {groups.length > 0 && (
          <FaqGroupTable groups={groups} labelsFor={labelsFor} canAdd={!readOnly}
            onAdd={(documentId) => setEditing({ id: null, documentId })}
            onImport={(documentId) => setImporting({ documentId })}
            onEdit={edit} onHistory={(id, code) => setHistory({ id, code })} />
        )}
      </div>
    </div>
  );
}
