/**
 * "Đề xuất loại kỹ năng" (`/skill-type-proposals`) — parity v2
 * màn đề xuất loại của v2.
 *
 * Trang sở hữu toàn bộ mutation (duyệt / từ chối / sửa / rút) để việc làm mới
 * query nằm ở MỘT chỗ; thẻ chỉ là phần hiển thị + thao tác.
 *
 * Quyền: `skill_type.list` để xem, `skill_type.review` để duyệt/từ chối,
 * `skill_type.propose` để gửi/sửa/rút. FE chỉ bật/tắt hiển thị theo
 * `capabilities`; quyết định thật ở backend (`require_permission`).
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { cn } from "@/lib/format";
import { api } from "@/lib/api";
import { useCapabilitySet } from "@/lib/useCapability";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";
import { ProposalCard } from "@/components/workforce/ProposalCard";
import { ProposeSkillTypeForm } from "@/components/workforce/ProposeSkillTypeForm";
import { type EditProposalBody, workforceApi, workforceErrorMessage } from "@/lib/workforceApi";

const MSG = defineMessages({
  tabPending: { id: "admin.skill-type-proposals.tab-pending", defaultMessage: "Chờ duyệt", description: "Tab đề xuất chờ duyệt" },
  tabApproved: { id: "admin.skill-type-proposals.tab-approved", defaultMessage: "Đã duyệt", description: "Tab đề xuất đã duyệt" },
  tabRejected: { id: "admin.skill-type-proposals.tab-rejected", defaultMessage: "Bị từ chối", description: "Tab đề xuất bị từ chối" },
  tabWithdrawn: { id: "admin.skill-type-proposals.tab-withdrawn", defaultMessage: "Đã rút", description: "Tab đề xuất đã rút" },
  tabAll: { id: "admin.skill-type-proposals.tab-all", defaultMessage: "Tất cả", description: "Tab tất cả đề xuất" },
  tabPropose: { id: "admin.skill-type-proposals.tab-propose", defaultMessage: "Gửi đề xuất", description: "Tab gửi đề xuất mới" },
  emptyPending: { id: "admin.skill-type-proposals.empty-pending", defaultMessage: "Không có đề xuất nào đang chờ duyệt.", description: "Gợi ý trống tab chờ duyệt" },
  emptyApproved: { id: "admin.skill-type-proposals.empty-approved", defaultMessage: "Chưa có đề xuất nào được duyệt.", description: "Gợi ý trống tab đã duyệt" },
  emptyRejected: { id: "admin.skill-type-proposals.empty-rejected", defaultMessage: "Chưa có đề xuất nào bị từ chối.", description: "Gợi ý trống tab bị từ chối" },
  emptyWithdrawn: { id: "admin.skill-type-proposals.empty-withdrawn", defaultMessage: "Chưa có đề xuất nào bị rút.", description: "Gợi ý trống tab đã rút" },
  emptyAll: { id: "admin.skill-type-proposals.empty-all", defaultMessage: "Chưa có đề xuất loại kỹ năng nào.", description: "Gợi ý trống tab tất cả / mặc định" },
  title: { id: "admin.skill-type-proposals.title", defaultMessage: "Đề xuất loại kỹ năng", description: "Tiêu đề trang" },
  desc: { id: "admin.skill-type-proposals.desc", defaultMessage: "Khi việc cần làm chưa có loại kỹ năng phù hợp, người dựng quy trình gửi đề xuất ở đây. Người duyệt xem xét, và loại kỹ năng được duyệt sẽ dùng được ngay khi dựng quy trình.", description: "Mô tả trang" },
  noAccess: { id: "admin.skill-type-proposals.no-access", defaultMessage: "Bạn chưa được cấp quyền xem đề xuất loại kỹ năng (skill_type.list). Liên hệ quản trị nền tảng.", description: "Cảnh báo thiếu quyền skill_type.list" },
  tablist: { id: "admin.skill-type-proposals.tablist", defaultMessage: "Khu vực đề xuất loại kỹ năng", description: "aria-label thanh tab" },
  loading: { id: "admin.skill-type-proposals.loading", defaultMessage: "Đang tải đề xuất…", description: "Spinner tải đề xuất" },
  loadError: { id: "admin.skill-type-proposals.load-error", defaultMessage: "Không tải được danh sách đề xuất.", description: "Lỗi tải danh sách đề xuất" },
  emptyTitle: { id: "admin.skill-type-proposals.empty-title", defaultMessage: "Chưa có đề xuất", description: "Tiêu đề trạng thái trống" },
});

const TABS = [
  { id: "pending", label: MSG.tabPending },
  { id: "approved", label: MSG.tabApproved },
  { id: "rejected", label: MSG.tabRejected },
  { id: "withdrawn", label: MSG.tabWithdrawn },
  { id: "all", label: MSG.tabAll },
  { id: "propose", label: MSG.tabPropose },
] as const;

type TabId = (typeof TABS)[number]["id"];

const EMPTY_HINT: Record<string, MessageDescriptor> = {
  pending: MSG.emptyPending,
  approved: MSG.emptyApproved,
  rejected: MSG.emptyRejected,
  withdrawn: MSG.emptyWithdrawn,
  all: MSG.emptyAll,
};

export function SkillTypeProposalsPage() {
  const tabStripRef = useTabStrip();
  const [tab, setTab] = useState<TabId>("pending");
  const [actionError, setActionError] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const caps = useCapabilitySet();
  // Đọc người dùng qua CHÍNH query `["auth","me"]` mà `useCapabilitySet` dùng (cùng
  // khoá ⇒ không gọi thêm request). Không dùng `api.currentUser()` vì nó là bản sao
  // trong RAM, không reactive: sau F5 nó là `null` tới khi query xong, và component
  // sẽ không re-render khi có kết quả ⇒ chủ sở hữu mất nút Sửa/Rút của chính mình.
  const me = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => api.me(),
    staleTime: 5 * 60 * 1000,
    retry: false,
    enabled: api.isAuthed(),
  });
  const currentUser = me.data?.username ?? "";

  const isList = tab !== "propose";
  const list = useQuery({
    queryKey: ["skill-type-proposals", tab],
    queryFn: () => workforceApi.listProposals(tab === "all" ? undefined : tab),
    enabled: isList,
  });

  /** Làm mới danh sách + catalog (loại kỹ năng mới vào picker sau khi duyệt). */
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["skill-type-proposals"] });
    queryClient.invalidateQueries({ queryKey: ["skill-types"] });
  };

  const onError = (error: unknown) => setActionError(workforceErrorMessage(error));
  const onDone = () => {
    setActionError(null);
    invalidate();
  };

  const approve = useMutation({ mutationFn: (id: string) => workforceApi.approveProposal(id), onSuccess: onDone, onError });
  const reject = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) => workforceApi.rejectProposal(id, reason),
    onSuccess: onDone, onError,
  });
  const edit = useMutation({
    mutationFn: ({ id, body }: { id: string; body: EditProposalBody }) => workforceApi.editProposal(id, body),
    onSuccess: onDone, onError,
  });
  const withdraw = useMutation({ mutationFn: (id: string) => workforceApi.withdrawProposal(id), onSuccess: onDone, onError });

  const busy = approve.isPending || reject.isPending || edit.isPending || withdraw.isPending;
  const items = list.data ?? [];

  return (
    <PageFrame className="ao-rise" head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      {caps.resolved && !caps.can("skill_type.list") && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noAccess)} />
        </div>
      )}

      <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tablist)} className={`mb-5 flex gap-1 ${TAB_STRIP_CLASS}`}>
        {TABS.map((tb) => (
          <button
            key={tb.id}
            type="button"
            role="tab"
            id={`proposal-tab-${tb.id}`}
            aria-selected={tab === tb.id}
            aria-controls={`proposal-panel-${tb.id}`}
            onClick={() => {
              setActionError(null);
              setTab(tb.id);
            }}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === tb.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t(tb.label)}
          </button>
        ))}
      </div>
      </>
    )}>
      <div role="tabpanel" id={`proposal-panel-${tab}`} aria-labelledby={`proposal-tab-${tab}`}>
        {actionError && <div className="mb-4"><ErrorNote message={actionError} /></div>}

        {tab === "propose" ? (
          <ProposeSkillTypeForm onProposed={invalidate} />
        ) : (
          <>
            {list.isLoading && <Spinner label={t(MSG.loading)} />}
            {list.isError && (
              <ErrorNote message={workforceErrorMessage(list.error, t(MSG.loadError))} />
            )}
            {!list.isLoading && !list.isError && items.length === 0 && (
              <EmptyState
                title={t(MSG.emptyTitle)}
                hint={t(EMPTY_HINT[tab] ?? MSG.emptyAll)}
              />
            )}
            <div className="flex flex-col gap-4">
              {items.map((p) => (
                <ProposalCard
                  key={p.id}
                  proposal={p}
                  canReview={caps.can("skill_type.review")}
                  isOwner={p.proposed_by === currentUser}
                  busy={busy}
                  onApprove={() => approve.mutate(p.id)}
                  onReject={(reason) => reject.mutate({ id: p.id, reason })}
                  onEdit={(body) => edit.mutate({ id: p.id, body })}
                  onWithdraw={() => withdraw.mutate(p.id)}
                />
              ))}
            </div>
          </>
        )}
      </div>
    </PageFrame>
  );
}
