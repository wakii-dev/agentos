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
import { EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { WriteConfirmationsSection } from "@/components/devices/WriteConfirmationsSection";
import {
  approvalErrorMessage,
  approvalsApi,
  isQuorumPending,
  quorumRemaining,
  type Approval,
  type ReasonCategory,
} from "@/lib/approvalsApi";
import { amendmentFieldErrors, type ApprovalAmendments } from "@/lib/approvalAmendments";

const TABS = [
  { id: "pending", label: "Chờ duyệt", empty: "Không có phiếu nào đang chờ bạn duyệt." },
  { id: "approved", label: "Đã duyệt", empty: "Chưa có phiếu nào được duyệt." },
  { id: "rejected", label: "Đã từ chối", empty: "Chưa có phiếu nào bị từ chối." },
  { id: "all", label: "Tất cả", empty: "Chưa có phiếu duyệt nào." },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function ApprovalsPage() {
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
        setNotice(
          `Đã ghi chữ ký của bạn. Phiếu cần thêm ${quorumRemaining(result)} người duyệt nữa mới chạy tiếp.`,
        );
        return;
      }
      setNotice(vars.status === "approved" ? "Đã duyệt phiếu." : "Đã từ chối phiếu.");
    },
    onError: (error) => {
      setDecideError(approvalErrorMessage(error));
      setAmendErrors(amendmentFieldErrors(error));
    },
  });

  const items = list.data ?? [];
  const activeTab = TABS.find((t) => t.id === tab) ?? TABS[0];
  const count = pendingCount.data;

  return (
    <>
      <PageHeader
        title="Phiếu duyệt"
        desc="Những việc nhân viên số đã làm xong nhưng cần một người thật đồng ý trước khi chạy tiếp. Mỗi quyết định phải kèm nhóm lý do và ghi chú để sau này tra lại được."
      />

      {can("devices.link") && <WriteConfirmationsSection />}

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền quyết định phiếu duyệt (approvals.decide). Bạn vẫn xem được danh sách, nhưng thao tác duyệt/từ chối sẽ bị từ chối." />
        </div>
      )}

      <div role="tablist" aria-label="Lọc phiếu duyệt theo trạng thái" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`approvals-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls="approvals-panel"
            onClick={() => {
              setTab(t.id);
              setNotice("");
            }}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === t.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t.label}
            {t.id === "pending" && count !== undefined && count > 0 && (
              <span className="ml-2 rounded-full bg-status-warn-bg px-1.5 py-0.5 text-xs text-status-warn">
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
        {list.isLoading && <Spinner label="Đang tải phiếu duyệt…" />}
        {list.isError && <ErrorNote message={approvalErrorMessage(list.error)} />}
        {!list.isLoading && !list.isError && items.length === 0 && (
          <EmptyState
            title={activeTab.empty}
            hint="Phiếu duyệt sinh ra từ bước cần người xác nhận trong quy trình đang chạy."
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
