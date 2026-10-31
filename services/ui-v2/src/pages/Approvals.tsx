/**
 * Trang "Phiếu duyệt" (`/approvals`) — parity v2 `pages-next/Approvals.tsx`.
 *
 * `GET /approvals?status=` + `POST /approvals/{id}/decide`. Quyết định phải kèm
 * nhóm lý do + ghi chú (ADR-0002); hộp quyết định ở `components/approvals/`.
 *
 * Hai điều dễ sai, xử lý tường minh ở đây:
 *   1. **Chưa đủ quorum**: backend trả `{status:"pending", approvals:k, required:N}`
 *      và KHÔNG chạy tiếp ca làm. Báo "đã duyệt" lúc đó là nói sai với người duyệt
 *      ⇒ hiện rõ còn thiếu bao nhiêu người.
 *   2. **403 tự duyệt việc của mình** (TD-0465): hiện nguyên lời backend trong hộp
 *      quyết định, không chỉ "thao tác thất bại".
 *
 * Phía trên danh sách phiếu: khu "Xác nhận gửi biểu mẫu trên máy" (spec
 * mcp-enablement R-13) — `components/devices/WriteConfirmationsSection.tsx`.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCapability, useCapabilitySet } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";
import { EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { WriteConfirmationsSection } from "@/components/devices/WriteConfirmationsSection";
import {
  approvalErrorMessage,
  listLoadErrorMessage,
  approvalsApi,
  isQuorumPending,
  quorumRemaining,
  type Approval,
  type ReasonCategory,
} from "@/lib/approvalsApi";
import { amendmentFieldErrors, type ApprovalAmendments } from "@/lib/approvalAmendments";

const MSG = defineMessages({
  tabPending: { id: "work.approvals.page.tab-pending", defaultMessage: "Chờ duyệt", description: "Tab phiếu đang chờ duyệt" },
  emptyPending: { id: "work.approvals.page.empty-pending", defaultMessage: "Không có phiếu nào đang chờ bạn duyệt.", description: "Trống: không có phiếu chờ" },
  tabApproved: { id: "work.approvals.page.tab-approved", defaultMessage: "Đã duyệt", description: "Tab phiếu đã duyệt" },
  emptyApproved: { id: "work.approvals.page.empty-approved", defaultMessage: "Chưa có phiếu nào được duyệt.", description: "Trống: chưa có phiếu đã duyệt" },
  tabRejected: { id: "work.approvals.page.tab-rejected", defaultMessage: "Đã từ chối", description: "Tab phiếu đã từ chối" },
  emptyRejected: { id: "work.approvals.page.empty-rejected", defaultMessage: "Chưa có phiếu nào bị từ chối.", description: "Trống: chưa có phiếu bị từ chối" },
  tabAll: { id: "work.approvals.page.tab-all", defaultMessage: "Tất cả", description: "Tab tất cả phiếu" },
  emptyAll: { id: "work.approvals.page.empty-all", defaultMessage: "Chưa có phiếu duyệt nào.", description: "Trống: chưa có phiếu nào" },
  quorumPending: {
    id: "work.approvals.page.quorum-pending",
    defaultMessage: "Đã ghi chữ ký của bạn. Phiếu cần thêm {n, plural, other {{n} người duyệt}} nữa mới chạy tiếp.",
    description: "Thông báo khi chưa đủ quorum; {n} = số người duyệt còn thiếu",
  },
  approved: { id: "work.approvals.page.approved", defaultMessage: "Đã duyệt phiếu.", description: "Thông báo sau khi duyệt" },
  rejected: { id: "work.approvals.page.rejected", defaultMessage: "Đã từ chối phiếu.", description: "Thông báo sau khi từ chối" },
  title: { id: "work.approvals.page.title", defaultMessage: "Phiếu duyệt", description: "Tiêu đề trang Phiếu duyệt" },
  desc: {
    id: "work.approvals.page.desc",
    defaultMessage: "Những việc nhân viên số đã làm xong nhưng cần một người thật đồng ý trước khi chạy tiếp. Mỗi quyết định phải kèm nhóm lý do và ghi chú để sau này tra lại được.",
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
});

const TABS = [
  { id: "pending", label: MSG.tabPending, empty: MSG.emptyPending },
  { id: "approved", label: MSG.tabApproved, empty: MSG.emptyApproved },
  { id: "rejected", label: MSG.tabRejected, empty: MSG.emptyRejected },
  { id: "all", label: MSG.tabAll, empty: MSG.emptyAll },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function ApprovalsPage() {
  const tabStripRef = useTabStrip();
  const [tab, setTab] = useState<TabId>("pending");
  const [selected, setSelected] = useState<Approval | null>(null);
  const [notice, setNotice] = useState<string>("");
  const [decideError, setDecideError] = useState<string>("");
  /** Lỗi theo ô sửa trên phiếu (R-10, 422 `fields`) — hiện dưới đúng ô. */
  const [amendErrors, setAmendErrors] = useState<Record<string, string>>({});
  const capability = useCapability("approvals.decide");
  const { can } = useCapabilitySet();
  const queryClient = useQueryClient();

  const list = useQuery({
    queryKey: ["approvals", tab],
    queryFn: () => approvalsApi.list(tab === "all" ? undefined : tab),
  });

  // Cùng queryKey với `list` khi đang ở tab "Chờ duyệt" ⇒ TanStack Query dedupe,
  // không gọi API hai lần.
  const pendingCount = useQuery({
    queryKey: ["approvals", "pending"],
    queryFn: () => approvalsApi.list("pending"),
    select: (rows) => rows.length,
  });

  const decide = useMutation({
    mutationFn: (vars: {
      id: string; status: "approved" | "rejected"; category: ReasonCategory; note: string;
      amendments?: ApprovalAmendments;
    }) =>
      approvalsApi.decide(vars.id, {
        status: vars.status,
        reason_category: vars.category,
        reason_note: vars.note,
        // R-10: chỉ khi người duyệt đã sửa ô — không sửa ⇒ thân y như cũ.
        ...(vars.amendments ? { amendments: vars.amendments } : {}),
      }),
    onSuccess: (result, vars) => {
      // Làm mới cả danh sách phiếu lẫn ca làm liên quan (trạng thái ca làm đổi
      // khi phiếu thành terminal).
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
      queryClient.invalidateQueries({ queryKey: ["run"] });
      setDecideError("");
      setAmendErrors({});
      setSelected(null);
      if (vars.status === "approved" && isQuorumPending(result)) {
        setNotice(t(MSG.quorumPending, { n: quorumRemaining(result) }));
        return;
      }
      setNotice(vars.status === "approved" ? t(MSG.approved) : t(MSG.rejected));
    },
    onError: (error) => {
      setDecideError(approvalErrorMessage(error));
      setAmendErrors(amendmentFieldErrors(error));
    },
  });

  const items = list.data ?? [];
  const activeTab = TABS.find((item) => item.id === tab) ?? TABS[0];
  const count = pendingCount.data;

  return (
    <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      {can("devices.link") && <WriteConfirmationsSection />}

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
              <span
                data-testid="approvals-pending-count"
                className={cn(
                  "ml-2 rounded-full px-1.5 py-0.5 text-xs",
                  // Tab đang chọn nằm trên gradient xanh: cặp warn không đạt 4.5:1 (1.28 light /
                  // 2.03 dark, #1658) ⇒ dùng viên trắng cố định + mực on-ai-action (6.08:1).
                  tab === item.id ? "bg-on-ai text-on-ai-action" : "bg-status-warn-bg text-status-warn",
                )}
              >
                {count}
              </span>
            )}
          </button>
        ))}
      </div>

      {notice && (
        <p className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {notice}
        </p>
      )}

      <div role="tabpanel" id="approvals-panel" aria-labelledby={`approvals-tab-${tab}`}>
        {list.isLoading && <Spinner label={t(MSG.loading)} />}
        {list.isError && <ErrorNote message={listLoadErrorMessage(list.error)} />}
        {!list.isLoading && !list.isError && items.length === 0 && (
          <EmptyState
            title={t(activeTab.empty)}
            hint={t(MSG.emptyHint)}
          />
        )}
        {items.length > 0 && (
          <ApprovalList
            items={items}
            onOpen={(a) => {
              setSelected(a);
              setDecideError("");
              setAmendErrors({});
              setNotice("");
            }}
          />
        )}
      </div>

      <ApprovalDecisionDialog
        approval={selected}
        onClose={() => {
          setSelected(null);
          setDecideError("");
          setAmendErrors({});
        }}
        deciding={decide.isPending}
        errorMessage={decideError}
        fieldErrors={amendErrors}
        onDecide={(status, category, note, amendments) => {
          if (!selected) return;
          decide.mutate({ id: selected.approval_id, status, category, note, amendments });
        }}
      />
    </>
  );
}
