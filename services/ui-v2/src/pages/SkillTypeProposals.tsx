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
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { cn } from "@/lib/format";
import { api } from "@/lib/api";
import { useCapabilitySet } from "@/lib/useCapability";
import { ProposalCard } from "@/components/workforce/ProposalCard";
import { ProposeSkillTypeForm } from "@/components/workforce/ProposeSkillTypeForm";
import { type EditProposalBody, workforceApi, workforceErrorMessage } from "@/lib/workforceApi";

const TABS = [
  { id: "pending", label: "Chờ duyệt" },
  { id: "approved", label: "Đã duyệt" },
  { id: "rejected", label: "Bị từ chối" },
  { id: "withdrawn", label: "Đã rút" },
  { id: "all", label: "Tất cả" },
  { id: "propose", label: "Gửi đề xuất" },
] as const;

type TabId = (typeof TABS)[number]["id"];

const EMPTY_HINT: Record<string, string> = {
  pending: "Không có đề xuất nào đang chờ duyệt.",
  approved: "Chưa có đề xuất nào được duyệt.",
  rejected: "Chưa có đề xuất nào bị từ chối.",
  withdrawn: "Chưa có đề xuất nào bị rút.",
  all: "Chưa có đề xuất loại kỹ năng nào.",
};

export function SkillTypeProposalsPage() {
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
    <div className="ao-rise">
      <PageHeader
        title="Đề xuất loại kỹ năng"
        desc="Khi việc cần làm chưa có loại kỹ năng phù hợp, người dựng quy trình gửi đề xuất ở đây. Người duyệt xem xét, và loại kỹ năng được duyệt sẽ dùng được ngay khi dựng quy trình."
      />

      {caps.resolved && !caps.can("skill_type.list") && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền xem đề xuất loại kỹ năng (skill_type.list). Liên hệ quản trị nền tảng." />
        </div>
      )}

      <div role="tablist" aria-label="Khu vực đề xuất loại kỹ năng" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`proposal-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`proposal-panel-${t.id}`}
            onClick={() => {
              setActionError(null);
              setTab(t.id);
            }}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === t.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`proposal-panel-${tab}`} aria-labelledby={`proposal-tab-${tab}`}>
        {actionError && <div className="mb-4"><ErrorNote message={actionError} /></div>}

        {tab === "propose" ? (
          <ProposeSkillTypeForm onProposed={invalidate} />
        ) : (
          <>
            {list.isLoading && <Spinner label="Đang tải đề xuất…" />}
            {list.isError && (
              <ErrorNote message={workforceErrorMessage(list.error, "Không tải được danh sách đề xuất.")} />
            )}
            {!list.isLoading && !list.isError && items.length === 0 && (
              <EmptyState
                title="Chưa có đề xuất"
                hint={EMPTY_HINT[tab] ?? "Chưa có đề xuất loại kỹ năng nào."}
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
    </div>
  );
}
