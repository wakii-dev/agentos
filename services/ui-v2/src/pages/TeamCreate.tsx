import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock3, Plus, Settings2 } from "lucide-react";
import { Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { Card, Spinner, EmptyState, ErrorNote, Button, Badge } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { isValidSessionId } from "@/lib/sessionId";
import { WizardEntry } from "@/components/wizard/WizardEntry";
import { WizardFlow } from "@/components/wizard/WizardFlow";
import { WizardShell } from "@/components/wizard/WizardShell";
import type { WizardFiles } from "@/components/wizard/wizardTypes";
import type { DraftListItem } from "@/lib/types";

/**
 * Tab "Tạo quy trình". Wizard 5 bước, state server-owned (session_id trên URL).
 * Danh sách nháp (đang thiết lập / đã kích hoạt) + "Tạo mới" (WizardEntry) + mở lại
 * draft (WizardFlow). ID draft đang mở là URL param (React Router = SoT), file vừa tạo
 * mang qua router state (ephemeral — refresh thì WizardFlow nạp lại từ draft).
 */
export function TeamCreatePage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  // React Router là source-of-truth cho ID draft đang mở (KHÔNG dùng state song song).
  const { sessionId } = useParams<{ sessionId?: string }>();
  // File vừa tạo (inputs/expected/recordings) mang theo qua navigate — ephemeral, mất khi
  // refresh (đúng ý: refresh thì WizardFlow load lại từ draft). Không phải nguồn ID.
  const createdFiles = (location.state as { files?: WizardFiles } | null)?.files ?? null;
  const [listMode, setListMode] = useState<"setup" | "activated">("setup");
  const isNew = location.pathname === "/workflows/new";

  const { data, isLoading, error } = useQuery({
    queryKey: ["drafts"],
    queryFn: () => api.listDrafts({ page_size: 100 }),
  });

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
  const visibleItems = listMode === "setup" ? drafts : activated;

  if (isNew) {
    return (
      <WizardShell
        step={1}
        actions={<Button variant="ghost" onClick={() => navigate("/workflows/drafts")}>← Về danh sách</Button>}
      >
        <WizardEntry
          onCreated={(sid, files) => {
            qc.invalidateQueries({ queryKey: ["drafts"] });
            navigate(`/workflows/new/${encodeURIComponent(sid)}`, { state: { files } });
          }}
        />
      </WizardShell>
    );
  }

  if (sessionId !== undefined) {
    // ID rác/sai từ URL → về danh sách an toàn (không gọi API với ID không hợp lệ).
    if (!isValidSessionId(sessionId)) return <Navigate to="/workflows/drafts" replace />;
    return (
      <WizardFlow
        sessionId={sessionId}
        initialFiles={createdFiles}
        onExit={() => {
          qc.invalidateQueries({ queryKey: ["drafts"] });
          navigate("/workflows/drafts");
        }}
      />
    );
  }

  return (
    <div className="flex flex-col lg:h-[calc(100dvh-4.5rem)] lg:overflow-hidden">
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
              <div className="text-xs font-bold uppercase tracking-[0.16em] text-accent">Quản lý quy trình</div>
              <h1 className="mt-2 text-3xl font-semibold tracking-[-0.035em] text-ink">Tạo quy trình</h1>
              <p className="mt-2 max-w-xl text-sm leading-6 text-muted">Thiết lập công việc thành quy trình nhất quán, có thể kiểm tra và chạy lại.</p>
            </div>
          </div>
          <Button className="shrink-0 px-5 py-3" onClick={() => navigate("/workflows/new")}>
            <Plus className="h-4 w-4" aria-hidden="true" /> Tạo quy trình mới
          </Button>
        </div>
        </section>

        <div className="mb-6 grid max-w-xl grid-cols-2 gap-2 rounded-2xl border border-line bg-card-2 p-1.5" role="tablist" aria-label="Trạng thái quy trình">
          <StatusTab
            active={listMode === "setup"}
            icon={Clock3}
            label="Đang thiết lập"
            count={drafts.length}
            onClick={() => setListMode("setup")}
          />
          <StatusTab
            active={listMode === "activated"}
            icon={CheckCircle2}
            label="Đã kích hoạt"
            count={activated.length}
            onClick={() => setListMode("activated")}
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 lg:overflow-y-auto lg:pr-2">
        <div className="mb-3">
          <h2 className="text-lg font-semibold text-ink">
            {listMode === "setup" ? "Quy trình đang thiết lập" : "Quy trình đã kích hoạt"}
          </h2>
          <p className="mt-1 text-sm text-muted">
            {listMode === "setup"
              ? "Mở lại đúng bước bạn đang làm dở."
              : "Các quy trình đã hoàn tất và đang sẵn sàng sử dụng."}
          </p>
        </div>
        {isLoading && <Spinner />}
        {error && <ErrorNote message="Không tải được danh sách bản nháp." />}
        {viewActivated.isError && <div className="mb-3"><ErrorNote message="Không tìm thấy quy trình đã kích hoạt tương ứng." /></div>}
        {data && visibleItems.length === 0 && (
          <EmptyState
            title={listMode === "setup" ? "Không có quy trình đang thiết lập" : "Chưa có quy trình nào được kích hoạt"}
            hint={listMode === "setup" ? "Bấm Tạo mới để bắt đầu." : "Quy trình sẽ xuất hiện ở đây sau khi hoàn tất thiết lập."}
          />
        )}
        <div className="grid gap-3 pb-2">
          {visibleItems.map((d: DraftListItem) => (
          <Card key={d.session_id} className="neon-hover flex items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-medium text-ink">{d.name || "Bản nháp chưa đặt tên"}</h3>
                {listMode === "activated"
                  ? <Badge className="bg-status-ok/10 text-status-ok">Đã kích hoạt</Badge>
                  : d.phase && <Badge className="bg-line-soft text-muted">{d.phase}</Badge>}
              </div>
              {d.updated_at && <div className="mt-0.5 text-xs text-muted">Cập nhật: {fmtDateTime(d.updated_at)}</div>}
            </div>
            <div className="flex items-center gap-2">
              {listMode === "setup" ? (
                <>
                  <Button onClick={() => navigate(`/workflows/new/${encodeURIComponent(d.session_id!)}`)}>Tiếp tục thiết lập</Button>
                  <Button variant="danger" disabled={del.isPending} onClick={() => del.mutate(d.session_id!)}>Xóa</Button>
                </>
              ) : (
                <>
                  <Button
                    variant="ghost"
                    disabled={viewActivated.isPending}
                    onClick={() => viewActivated.mutate(d.session_id!)}
                  >
                    {viewActivated.isPending && viewActivated.variables === d.session_id ? "Đang mở…" : "Thông tin & lịch chạy"}
                  </Button>
                  <Button variant="danger" disabled={del.isPending} onClick={() => del.mutate(d.session_id!)}>Xóa</Button>
                </>
              )}
            </div>
          </Card>
          ))}
        </div>
      </div>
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
