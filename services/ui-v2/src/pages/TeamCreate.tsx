import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock3, Plus, Settings2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { ConfirmDialog } from "@/components/sessions/ConfirmDialog";
import { Card, Spinner, EmptyState, ErrorNote, Button, Badge } from "@/components/ui";
import { SearchBox } from "@/components/SearchBox";
import { WIZARD_STEPS } from "@/components/wizard/WizardShell";
import { enumLabel, enumTitle } from "@/lib/enumLabel";
import { fmtDateTime } from "@/lib/format";
import type { DraftListItem } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";
import { SHELL_PAGE_HEIGHT_CLASS } from "@/lib/shellLayout";
import { useShellFramed } from "@/components/shell/ShellPageContext";
import { FAB_CLEARANCE_LG_CLASS } from "@/components/feedback/FeedbackButton";

const MSG = defineMessages({
  eyebrow: { id: "teach.team-create-page.eyebrow", defaultMessage: "Quản lý quy trình", description: "Dòng chữ nhỏ phía trên tiêu đề trang danh sách quy trình" },
  title: { id: "teach.team-create-page.title", defaultMessage: "Tạo quy trình", description: "Tiêu đề trang danh sách quy trình đang thiết lập/đã kích hoạt" },
  desc: { id: "teach.team-create-page.desc", defaultMessage: "Thiết lập công việc thành quy trình nhất quán, có thể kiểm tra và chạy lại.", description: "Mô tả dưới tiêu đề trang" },
  create: { id: "teach.team-create-page.create", defaultMessage: "Tạo quy trình mới", description: "Nút mở trang Dạy việc để tạo quy trình mới" },
  tabsLabel: { id: "teach.team-create-page.tabs-label", defaultMessage: "Trạng thái quy trình", description: "aria-label nhóm tab trạng thái quy trình" },
  tabSetup: { id: "teach.team-create-page.tab-setup", defaultMessage: "Đang thiết lập", description: "Tab: quy trình đang thiết lập" },
  tabActivated: { id: "teach.team-create-page.tab-activated", defaultMessage: "Đã kích hoạt", description: "Tab: quy trình đã kích hoạt" },
  headSetup: { id: "teach.team-create-page.head-setup", defaultMessage: "Quy trình đang thiết lập", description: "Tiêu đề danh sách quy trình đang thiết lập" },
  headActivated: { id: "teach.team-create-page.head-activated", defaultMessage: "Quy trình đã kích hoạt", description: "Tiêu đề danh sách quy trình đã kích hoạt" },
  hintSetup: { id: "teach.team-create-page.hint-setup", defaultMessage: "Mở lại đúng bước bạn đang làm dở.", description: "Mô tả danh sách đang thiết lập" },
  hintActivated: { id: "teach.team-create-page.hint-activated", defaultMessage: "Các quy trình đã hoàn tất và đang sẵn sàng sử dụng.", description: "Mô tả danh sách đã kích hoạt" },
  loadError: { id: "teach.team-create-page.load-error", defaultMessage: "Không tải được danh sách bản nháp.", description: "Lỗi tải danh sách bản nháp" },
  notFound: { id: "teach.team-create-page.not-found", defaultMessage: "Không tìm thấy quy trình đã kích hoạt tương ứng.", description: "Lỗi khi mở quy trình đã kích hoạt không tìm thấy" },
  emptySetup: { id: "teach.team-create-page.empty-setup", defaultMessage: "Không có quy trình đang thiết lập", description: "Tiêu đề trạng thái rỗng: không có quy trình đang thiết lập" },
  emptyActivated: { id: "teach.team-create-page.empty-activated", defaultMessage: "Chưa có quy trình nào được kích hoạt", description: "Tiêu đề trạng thái rỗng: chưa có quy trình đã kích hoạt" },
  emptySetupHint: { id: "teach.team-create-page.empty-setup-hint", defaultMessage: "Bấm Tạo mới để bắt đầu.", description: "Gợi ý trạng thái rỗng đang thiết lập" },
  emptyActivatedHint: { id: "teach.team-create-page.empty-activated-hint", defaultMessage: "Quy trình sẽ xuất hiện ở đây sau khi hoàn tất thiết lập.", description: "Gợi ý trạng thái rỗng đã kích hoạt" },
  untitled: { id: "teach.team-create-page.untitled", defaultMessage: "Bản nháp chưa đặt tên", description: "Tên hiển thị khi bản nháp chưa có tên" },
  badgeActivated: { id: "teach.team-create-page.badge-activated", defaultMessage: "Đã kích hoạt", description: "Huy hiệu trạng thái đã kích hoạt trên thẻ quy trình" },
  updated: { id: "teach.team-create-page.updated", defaultMessage: "Cập nhật: {at}", description: "Thời điểm cập nhật cuối; {at} đã định dạng" },
  resume: { id: "teach.team-create-page.resume", defaultMessage: "Tiếp tục thiết lập", description: "Nút mở lại bản nháp đang thiết lập" },
  opening: { id: "teach.team-create-page.opening", defaultMessage: "Đang mở…", description: "Nút khi đang mở quy trình đã kích hoạt" },
  info: { id: "teach.team-create-page.info", defaultMessage: "Thông tin & lịch chạy", description: "Nút mở trang thông tin và lịch chạy của quy trình" },
  delete: { id: "teach.team-create-page.delete", defaultMessage: "Xóa", description: "Nút xóa bản nháp/quy trình" },
  search: { id: "teach.team-create-page.search", defaultMessage: "Tìm theo tên", description: "Nhãn ô tìm quy trình trong danh sách" },
  searchPh: { id: "teach.team-create-page.search-ph", defaultMessage: "Gõ một phần tên quy trình…", description: "Gợi ý trong ô tìm quy trình" },
  noMatch: { id: "teach.team-create-page.no-match", defaultMessage: "Không có quy trình nào khớp “{q}”.", description: "Khi ô tìm không khớp quy trình nào; {q} = từ khoá" },
  deleteTitle: { id: "teach.team-create-page.delete-title", defaultMessage: "Xóa bản nháp {name}?", description: "Tiêu đề hộp xác nhận xóa bản nháp; {name} = tên bản nháp" },
  deleteBody: { id: "teach.team-create-page.delete-body", defaultMessage: "Bản nháp {name} sẽ bị xóa vĩnh viễn. Hành động này không thể hoàn tác.", description: "Cảnh báo khi xóa bản nháp; {name} = tên bản nháp" },
  deactivate: { id: "teach.team-create-page.deactivate", defaultMessage: "Ngừng kích hoạt", description: "Nút ngừng kích hoạt quy trình đã kích hoạt (cũng là nút xác nhận trong hộp thoại)" },
  deactivateTitle: { id: "teach.team-create-page.deactivate-title", defaultMessage: "Ngừng kích hoạt quy trình {name}?", description: "Tiêu đề hộp xác nhận ngừng kích hoạt quy trình đã kích hoạt; {name} = tên quy trình" },
  deactivateBody: { id: "teach.team-create-page.deactivate-body", defaultMessage: "Quy trình {name} sẽ ngừng chạy: workflow được lưu trữ và lịch chạy tự động bị huỷ. Quy trình không bị xóa.", description: "Mô tả hậu quả khi ngừng kích hoạt quy trình; {name} = tên quy trình" },
});

/**
 * `phase` durable của bản nháp (`routes_teams_drafts._ALLOWED_PHASES`) → tên bước đang dở, CÙNG chữ
 * với thanh bước của biểu mẫu (`WIZARD_STEPS`, ánh xạ ngược `STEP_PHASE`). Giai đoạn lạ ⇒ `enumLabel`
 * làm đẹp mã (không in mã máy thô, không ném) và báo một lần (#1735).
 */
const PHASE_LABELS = {
  recruit: WIZARD_STEPS[0], propose: WIZARD_STEPS[1], orchestrate: WIZARD_STEPS[2],
  trial: WIZARD_STEPS[3], activate: WIZARD_STEPS[4],
};

/**
 * Danh sách quy trình của người dùng — **chỉ** là danh sách (đang thiết lập / đã kích
 * hoạt), không phải một wizard.
 *
 * `App.tsx` mount trang này ở **một** đường duy nhất: `/workflows/drafts`, và người
 * dùng tới đây từ "Bản nháp đang dở" ở trang Dạy việc (`TeachWorkflow`) hoặc "← Về
 * danh sách" ở trang thông tin quy trình đã kích hoạt — nó không phải một mục nav
 * (`lib/nav.ts`). Việc dạy một quy trình (tạo mới hoặc mở lại bản nháp) thuộc trang
 * **Dạy việc**: `/workflows/new` và `/workflows/new/:sessionId` → `TeachWorkflowPage`.
 *
 * Vì thế trang này KHÔNG còn hai nhánh wizard cũ (`isNew` → `WizardEntry`,
 * `:sessionId` → `WizardFlow`): không route nào tới được chúng, nên chúng là code chết
 * — giữ lại chỉ làm người đọc tin rằng có một cửa thứ hai (O-5 phần b, quyết định B
 * câu 5 = A).
 *
 * Luồng người dùng không mất gì: "Tạo quy trình mới" mở `/workflows/new`, "Tiếp tục
 * thiết lập" mở `/workflows/new/:sessionId` — cả hai là Dạy việc, đúng tinh thần "hội
 * thoại là bề mặt chính".
 */
export function TeamCreatePage() {
  useShellFramed();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [listMode, setListMode] = useState<"setup" | "activated">("setup");
  const [query, setQuery] = useState("");
  // Xóa là mất vĩnh viễn ⇒ hộp xác nhận trước khi gửi DELETE (#1728). BE `delete_draft` với mục
  // đã kích hoạt KHÔNG xóa mà ngừng kích hoạt (lưu trữ workflow, huỷ lịch) ⇒ chữ theo `status`.
  const [confirmDelete, setConfirmDelete] = useState<DraftListItem | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["drafts"],
    queryFn: () => api.listDrafts({ page_size: 100 }),
  });

  const confirmIsActivated = confirmDelete?.status === "activated";
  const confirmName = confirmDelete?.name || t(MSG.untitled);

  const del = useMutation({
    mutationFn: (id: string) => api.deleteDraft(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["drafts"] }),
  });

  const viewActivated = useMutation({
    mutationFn: async (sessionIdToOpen: string) => {
      const response = await api.getDraft(sessionIdToOpen);
      const draft = (response.data ?? response) as Record<string, unknown>;
      const activation = draft.activation as Record<string, unknown> | undefined;
      const workflowId = activation?.workflow_id;
      if (typeof workflowId !== "string" || !workflowId) throw new Error("missing workflow_id");
      return workflowId;
    },
    onSuccess: (workflowId) => navigate(`/workflows/${encodeURIComponent(workflowId)}/detail`),
  });

  const drafts = data?.items.filter((item) => item.status !== "activated") ?? [];
  const activated = data?.items.filter((item) => item.status === "activated") ?? [];
  const listItems = listMode === "setup" ? drafts : activated;
  const needle = query.trim().toLocaleLowerCase();
  const visibleItems = needle ? listItems.filter((d) => (d.name ?? "").toLocaleLowerCase().includes(needle)) : listItems;

  return (
    <div className={`flex flex-col ${SHELL_PAGE_HEIGHT_CLASS} lg:overflow-hidden ${FAB_CLEARANCE_LG_CLASS}`}>
      <div className="shrink-0">
        <section className="relative mb-6 overflow-hidden rounded-3xl border border-accent/20 bg-card px-6 py-6 shadow-[var(--shadow-card)] sm:px-8">
        <div className="pointer-events-none absolute -right-12 -top-20 h-48 w-48 rounded-full bg-domain-operations/15 blur-3xl" aria-hidden="true" />
        <div className="pointer-events-none absolute bottom-0 left-1/3 h-20 w-56 rounded-full bg-accent/10 blur-3xl" aria-hidden="true" />
        <div className="relative flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
          <div className="flex items-start gap-4">
            <div className="bg-gradient-ai glow-ai grid h-12 w-12 shrink-0 place-items-center rounded-2xl text-on-ai">
              <Settings2 className="h-6 w-6" aria-hidden="true" />
            </div>
            <div>
              <div className="text-xs font-bold uppercase tracking-[0.16em] text-accent">{t(MSG.eyebrow)}</div>
              <h1 className="mt-2 text-3xl font-semibold tracking-[-0.035em] text-ink">{t(MSG.title)}</h1>
              <p className="mt-2 max-w-xl text-sm leading-6 text-muted">{t(MSG.desc)}</p>
            </div>
          </div>
          <Button className="shrink-0 px-5 py-3" onClick={() => navigate("/workflows/new")}>
            <Plus className="h-4 w-4" aria-hidden="true" /> {t(MSG.create)}
          </Button>
        </div>
        </section>

        <div className="mb-6 grid max-w-xl grid-cols-2 gap-2 rounded-2xl border border-line bg-card-2 p-1.5" role="tablist" aria-label={t(MSG.tabsLabel)}>
          <StatusTab
            active={listMode === "setup"}
            icon={Clock3}
            label={t(MSG.tabSetup)}
            count={drafts.length}
            onClick={() => setListMode("setup")}
          />
          <StatusTab
            active={listMode === "activated"}
            icon={CheckCircle2}
            label={t(MSG.tabActivated)}
            count={activated.length}
            onClick={() => setListMode("activated")}
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 scrollbar-ui lg:overflow-y-auto lg:pr-2">
        <div className="mb-3">
          <h2 className="text-lg font-semibold text-ink">
            {t(listMode === "setup" ? MSG.headSetup : MSG.headActivated)}
          </h2>
          <p className="mt-1 text-sm text-muted">
            {t(listMode === "setup" ? MSG.hintSetup : MSG.hintActivated)}
          </p>
        </div>
        {listItems.length > 0 && (
          <SearchBox className="mb-3 max-w-sm" label={t(MSG.search)} value={query} onChange={setQuery} placeholder={t(MSG.searchPh)} />
        )}
        {isLoading && <Spinner />}
        {error && <ErrorNote message={t(MSG.loadError)} />}
        {viewActivated.isError && <div className="mb-3"><ErrorNote message={t(MSG.notFound)} /></div>}
        {data && listItems.length > 0 && visibleItems.length === 0 && (
          <EmptyState title={t(MSG.noMatch, { q: query.trim() })} />
        )}
        {data && listItems.length === 0 && (
          <EmptyState
            title={t(listMode === "setup" ? MSG.emptySetup : MSG.emptyActivated)}
            hint={t(listMode === "setup" ? MSG.emptySetupHint : MSG.emptyActivatedHint)}
          />
        )}
        <div className="grid gap-3 pb-2">
          {visibleItems.map((d: DraftListItem) => (
          <Card key={d.session_id} className="neon-hover flex items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-medium text-ink" data-i18n="user-content">{d.name || t(MSG.untitled)}</h3>
                {listMode === "activated"
                  ? <Badge className="bg-status-ok/10 text-status-ok">{t(MSG.badgeActivated)}</Badge>
                  : d.phase && <Badge className="bg-line-soft text-muted" title={enumTitle(d.phase)}>{enumLabel(PHASE_LABELS, d.phase, "PHASE_LABELS")}</Badge>}
              </div>
              {d.updated_at && <div className="mt-0.5 text-xs text-muted">{t(MSG.updated, { at: fmtDateTime(d.updated_at) })}</div>}
            </div>
            <div className="flex items-center gap-2">
              {listMode === "setup" ? (
                <>
                  <Button onClick={() => navigate(`/workflows/new/${encodeURIComponent(d.session_id!)}`)}>{t(MSG.resume)}</Button>
                  <Button variant="danger" disabled={del.isPending} onClick={() => setConfirmDelete(d)}>{t(MSG.delete)}</Button>
                </>
              ) : (
                <>
                  <Button
                    variant="ghost"
                    disabled={viewActivated.isPending}
                    onClick={() => viewActivated.mutate(d.session_id!)}
                  >
                    {t(viewActivated.isPending && viewActivated.variables === d.session_id ? MSG.opening : MSG.info)}
                  </Button>
                  <Button variant="danger" disabled={del.isPending} onClick={() => setConfirmDelete(d)}>{t(MSG.deactivate)}</Button>
                </>
              )}
            </div>
          </Card>
          ))}
        </div>
      </div>

      <ConfirmDialog
        open={confirmDelete !== null}
        onClose={() => setConfirmDelete(null)}
        title={t(confirmIsActivated ? MSG.deactivateTitle : MSG.deleteTitle, { name: confirmName })}
        confirmLabel={t(confirmIsActivated ? MSG.deactivate : MSG.delete)}
        pending={del.isPending}
        onConfirm={() => {
          if (confirmDelete?.session_id) del.mutate(confirmDelete.session_id);
        }}
      >
        {t(confirmIsActivated ? MSG.deactivateBody : MSG.deleteBody, { name: confirmName })}
      </ConfirmDialog>
    </div>
  );
}

function StatusTab({ active, icon: Icon, label, count, onClick }: {
  active: boolean;
  icon: typeof Clock3;
  label: string;
  count: number;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`flex min-h-12 items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold transition duration-200 ${active ? "bg-gradient-ai text-on-ai shadow-[var(--glow-ai)]" : "text-muted hover:bg-card hover:text-ink"}`}
    >
      <Icon className="h-4 w-4" aria-hidden="true" />
      <span>{label}</span>
      <span className={`rounded-full px-2 py-0.5 text-xs ${active ? "bg-on-ai/16 text-on-ai" : "bg-line-soft text-muted"}`}>{count}</span>
    </button>
  );
}
