/**
 * Trang "Phiếu duyệt" (`/approvals`) — parity v2 `pages-next/Approvals.tsx`.
 *
 * `GET /approvals?status=` + `POST /approvals/{id}/decide`. Đồng ý gửi ngay (không ghi chú); Từ chối
 * mở hộp ghi chú bắt buộc (ADR-0104, approval-mail-row-reject-note); hộp quyết định ở `components/approvals/`.
 *
 * Hai điều dễ sai, xử lý tường minh ở đây:
 *   1. **Chưa đủ quorum**: backend trả `{status:"pending", approvals:k, required:N}`
 *      và KHÔNG chạy tiếp ca làm. Báo "đã duyệt" lúc đó là nói sai với người duyệt
 *      ⇒ hiện rõ còn thiếu bao nhiêu người.
 *   2. **403 tự duyệt việc của mình** (TD-0465): hiện nguyên lời backend trong hộp
 *      quyết định, không chỉ "thao tác thất bại".
 *
 * Đầu trang (tiêu đề + ⓘ, tab, bộ lọc, dòng đếm) đứng yên, chỉ phần dưới cuộn (`PageFrame`, spec approval-ux-wave-3 B-1/B-2).
 * Đầu vùng cuộn: khu "Xác nhận gửi biểu mẫu trên máy" (spec
 * mcp-enablement R-13) — `components/devices/WriteConfirmationsSection.tsx`.
 *
 * Tab + bộ lọc sống trên URL (`useApprovalFilters`, spec approvals-filter R-9); lọc thật chạy ở server
 * (`approvalsApi.list(status, filters)`). Badge "Chờ duyệt" luôn là số CHƯA lọc (R-10).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApprovalList, useApprovalStateFilter } from "@/lib/useApprovalList";
import { ApprovalStateFilterBar } from "@/components/approvals/ApprovalStateFilter";
import { useCapability, useCapabilitySet } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";
import { useApprovalFilters } from "@/lib/useApprovalFilters";
import { useApprovalDeepLink } from "@/lib/useApprovalDeepLink";
import { dateRangeInvalid, isFilterActive } from "@/lib/approvalFilters";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { ApprovalFilterBar } from "@/components/approvals/ApprovalFilterBar";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import { FailedRunsPanel } from "@/components/approvals/FailedRunsPanel";
import { FAILED_MSG } from "@/components/approvals/FailedRunsPanel.messages";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { decisionNotice, useApprovalDecision } from "@/components/approvals/useApprovalDecision";
import { WriteConfirmationsSection } from "@/components/devices/WriteConfirmationsSection";
import { PageFrame } from "@/components/PageFrame";
import { TabCountBadge } from "@/components/TabCountBadge";
import { listLoadErrorMessage, approvalsApi, type Approval } from "@/lib/approvalsApi";
import { FAILED_RUNS_KEY, failedRunsApi } from "@/lib/failedRunsApi";

const MSG = defineMessages({
  tabPending: { id: "work.approvals.page.tab-pending", defaultMessage: "Chờ duyệt", description: "Tab phiếu đang chờ duyệt" },
  emptyPending: { id: "work.approvals.page.empty-pending", defaultMessage: "Không có phiếu nào đang chờ bạn duyệt.", description: "Trống: không có phiếu chờ" },
  tabApproved: { id: "work.approvals.page.tab-approved", defaultMessage: "Đã duyệt", description: "Tab phiếu đã duyệt" },
  emptyApproved: { id: "work.approvals.page.empty-approved", defaultMessage: "Chưa có phiếu nào được duyệt.", description: "Trống: chưa có phiếu đã duyệt" },
  tabRejected: { id: "work.approvals.page.tab-rejected", defaultMessage: "Đã từ chối", description: "Tab phiếu đã từ chối" },
  emptyRejected: { id: "work.approvals.page.empty-rejected", defaultMessage: "Chưa có phiếu nào bị từ chối.", description: "Trống: chưa có phiếu bị từ chối" },
  tabAll: { id: "work.approvals.page.tab-all", defaultMessage: "Tất cả", description: "Tab tất cả phiếu" },
  emptyAll: { id: "work.approvals.page.empty-all", defaultMessage: "Chưa có phiếu duyệt nào.", description: "Trống: chưa có phiếu nào" },
  title: { id: "work.approvals.page.title", defaultMessage: "Phiếu duyệt", description: "Tiêu đề trang Phiếu duyệt" },
  desc: {
    id: "work.approvals.page.desc",
    defaultMessage: "Những việc nhân viên số đã làm xong nhưng cần một người thật đồng ý trước khi chạy tiếp. Đồng ý duyệt là gửi ngay; Từ chối sẽ hỏi một ghi chú nói rõ vì sao để sau này tra lại được.",
    description: "Mô tả trang Phiếu duyệt",
  },
  noDecide: {
    id: "work.approvals.page.no-decide",
    defaultMessage: "Bạn chưa được cấp quyền quyết định phiếu duyệt (approvals.decide). Bạn vẫn xem được danh sách, nhưng thao tác duyệt/từ chối sẽ bị từ chối.",
    description: "Cảnh báo khi thiếu quyền approvals.decide (giữ nguyên tên quyền)",
  },
  tablist: { id: "work.approvals.page.tablist", defaultMessage: "Lọc phiếu duyệt theo trạng thái", description: "aria-label nhóm tab lọc theo trạng thái" },
  loading: { id: "work.approvals.page.loading", defaultMessage: "Đang tải phiếu duyệt…", description: "Spinner khi tải danh sách phiếu" },
  emptyHint: { id: "work.approvals.page.empty-hint", defaultMessage: "Phiếu duyệt sinh ra từ bước cần người xác nhận trong quy trình đang chạy.", description: "Gợi ý khi danh sách trống" },
  emptyFiltered: { id: "work.approvals.page.empty-filtered", defaultMessage: "Không có phiếu nào khớp bộ lọc.", description: "Trống vì bộ lọc/ô tìm đang bật loại hết phiếu (khác với chưa có phiếu nào)" },
  more: { id: "work.approvals.page.more", defaultMessage: "Xem thêm", description: "Nút nạp thêm 10 phiếu (tab lịch sử)" },
  moreLoading: { id: "work.approvals.page.more-loading", defaultMessage: "Đang tải thêm…", description: "Nút Xem thêm khi đang tải" },
  countMore: { id: "work.approvals.page.count-more", defaultMessage: "Đang hiện {count} phiếu — bấm Xem thêm để xem tiếp", description: "Dòng đếm khi còn trang sau; {count} = số phiếu đang hiện" },
  emptyFilteredHint: { id: "work.approvals.page.empty-filtered-hint", defaultMessage: "Thử bỏ bớt bộ lọc, đổi từ khoá tìm kiếm hoặc bấm Xoá lọc.", description: "Gợi ý dưới thông báo không có phiếu khớp bộ lọc" },
});

const TABS = [
  { id: "pending", label: MSG.tabPending, empty: MSG.emptyPending },
  // Thứ tự hiển thị (spec ui-ux-polish-wave-2 R-B1): việc cần làm trước, lịch sử sau. Giá trị `?tab=` không đổi.
  // Tab "Cần xử lý" (spec approvals-rejected-block-failed-runs R-4): nội dung do FailedRunsPanel, không có bộ lọc phiếu.
  { id: "failed", label: FAILED_MSG.tab, empty: FAILED_MSG.empty },
  { id: "approved", label: MSG.tabApproved, empty: MSG.emptyApproved },
  { id: "rejected", label: MSG.tabRejected, empty: MSG.emptyRejected },
  { id: "all", label: MSG.tabAll, empty: MSG.emptyAll },
] as const;

/** Option của bộ lọc: đọc lại sau 30s là đủ (không đổi theo từng phím gõ). */
const FACETS_STALE_MS = 30_000;

export function ApprovalsPage() {
  const tabStripRef = useTabStrip();
  const { tab, setTab, filters, applied, patch, clear, sort, setSort } = useApprovalFilters();
  const [selected, setSelected] = useState<Approval | null>(null);
  const [notice, setNotice] = useState<string>("");
  const capability = useCapability("approvals.decide");
  const { can } = useCapabilitySet();

  const tabStatus = tab === "all" ? undefined : tab;
  const onFailedTab = tab === "failed";
  const rangeInvalid = dateRangeInvalid(applied);
  const filterActive = isFilterActive(applied);

  // approvals-pagination-expiry: Chờ duyệt nạp đủ; các tab lịch sử theo trang 10 + "Xem thêm".
  const { states, setStates } = useApprovalStateFilter();
  const list = useApprovalList({
    tab, filters: applied, sort, states, enabled: !rangeInvalid && !onFailedTab,
  });

  // KHÔNG kèm bộ lọc: badge luôn là số phiếu chờ duyệt chưa lọc (R-10). Cùng khoá với ChatApprovalCard.
  const pendingCount = useQuery({
    queryKey: ["approvals", "pending"],
    queryFn: () => approvalsApi.list("pending"),
    select: (rows) => rows.length,
  });

  // Option bộ lọc (priority / project / người duyệt) — tính ở server trên đúng tập phiếu người đọc được thấy.
  const facets = useQuery({
    queryKey: ["approvals", "facets", tab],
    queryFn: () => approvalsApi.facets(tabStatus),
    staleTime: FACETS_STALE_MS,
    enabled: !onFailedTab,
  });

  // Viên đếm trên tab "Chạy lỗi": cùng khoá + hàm với FailedRunsPanel ⇒ một lần gọi, không lệch số.
  const failedCount = useQuery({
    queryKey: FAILED_RUNS_KEY,
    queryFn: failedRunsApi.list,
    select: (rows) => rows.length,
  }).data;

  const decision = useApprovalDecision({
    onDecided: (result, vars) => {
      setSelected(null);
      setNotice(decisionNotice(vars.status, result));
    },
  });

  const openApproval = (a: Approval) => {
    setSelected(a);
    decision.clearErrors();
    setNotice("");
  };
  // `?id=` từ thông báo "Phiếu duyệt mới" (spec portal-notifications R-3) — chỉ xét danh sách thật của tab.
  useApprovalDeepLink({ items: list.settled, tab, setTab, onOpen: openApproval });

  const items = list.items;
  // Đang chờ dữ liệu của khoá mới mà chỉ có danh sách cũ (placeholderData) và danh sách cũ trống ⇒ chưa được
  // kết luận "không có phiếu" (sẽ nói sai trong lúc tải).
  const loading = list.isLoading || (!rangeInvalid && list.isPlaceholderData && items.length === 0);
  // Hộp quyết định đọc bản mới nhất của phiếu đang mở (khung vàng #2156 tắt khi đọc lại).
  const current = items.find((a) => a.approval_id === selected?.approval_id) ?? selected;
  const activeTab = TABS.find((item) => item.id === tab) ?? TABS[0];
  const count = pendingCount.data;
  // Dòng đếm: chỉ khi có số thật (không đang tải / lỗi / khoảng ngày sai); vùng live luôn có trong DOM.
  const showCount = !loading && !list.isError && !rangeInvalid && list.settled !== undefined;

  const head = (
    <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noDecide)} />
        </div>
      )}

      <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tablist)} className={`mb-5 flex gap-1 ${TAB_STRIP_CLASS}`}>
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            id={`approvals-tab-${item.id}`}
            aria-selected={tab === item.id}
            aria-controls="approvals-panel"
            onClick={() => {
              setTab(item.id);
              setNotice("");
            }}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === item.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t(item.label)}
            {item.id === "pending" && count !== undefined && count > 0 && (
              <TabCountBadge data-testid="approvals-pending-count" active={tab === item.id}>
                {count}
              </TabCountBadge>
            )}
            {item.id === "failed" && failedCount !== undefined && failedCount > 0 && (
              <TabCountBadge data-testid="approvals-failed-count" active={tab === item.id}>
                {failedCount}
              </TabCountBadge>
            )}
          </button>
        ))}
      </div>

      {!onFailedTab && (
        <div className="mb-5">
          <ApprovalFilterBar
            tab={tab}
            filters={filters}
            facets={facets.data}
            sort={sort}
            onChange={patch}
            onClear={clear}
            onSort={setSort}
          />
        </div>
      )}
      {tab === "all" && (
        <div className="mb-4">
          <ApprovalStateFilterBar value={states} onChange={setStates} />
        </div>
      )}
      {!onFailedTab && (
        <p role="status" className="mb-3 min-h-5 text-sm text-muted">
          {showCount ? t(list.hasMore ? MSG.countMore : FILTER_MSG.count, { count: items.length }) : ""}
        </p>
      )}
    </>
  );

  return (
    <PageFrame head={head}>
      {can("devices.link") && <WriteConfirmationsSection />}

      {notice && (
        <p className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {notice}
        </p>
      )}

      <div role="tabpanel" id="approvals-panel" aria-labelledby={`approvals-tab-${tab}`}>
        {onFailedTab ? <FailedRunsPanel /> : (
          <>
            {loading && <Spinner label={t(MSG.loading)} />}
            {list.isError && <ErrorNote message={listLoadErrorMessage(list.error)} />}
            {rangeInvalid && <ErrorNote message={t(FILTER_MSG.dateOrder)} />}
            {!loading && !list.isError && !rangeInvalid && items.length === 0 && (
              filterActive ? (
                <EmptyState title={t(MSG.emptyFiltered)} hint={t(MSG.emptyFilteredHint)} />
              ) : (
                <EmptyState
                  title={t(activeTab.empty)}
                  hint={t(MSG.emptyHint)}
                />
              )
            )}
            {items.length > 0 && (
              <ApprovalList
                items={items}
                onOpen={openApproval}
              />
            )}
            {list.hasMore && (
              <div className="mt-4 flex justify-center">
                <Button variant="ghost" onClick={list.loadMore} disabled={list.loadingMore}>
                  {t(list.loadingMore ? MSG.moreLoading : MSG.more)}
                </Button>
              </div>
            )}
          </>
        )}
      </div>

      <ApprovalDecisionDialog
        approval={current}
        onClose={() => {
          setSelected(null);
          decision.clearErrors();
        }}
        deciding={decision.deciding}
        errorMessage={decision.errorMessage}
        fieldErrors={decision.fieldErrors}
        onDecide={(status, note, amendments, prefilled) => {
          if (!selected) return;
          decision.decide({ id: selected.approval_id, status, note, amendments, prefilled });
        }}
      />
    </PageFrame>
  );
}
