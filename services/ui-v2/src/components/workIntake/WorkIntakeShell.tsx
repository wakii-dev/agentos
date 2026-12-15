/**
 * Khung 3 bước "Đăng ký Oshin số" (spec work-intake T-16; prototype header `.brand` + `.tabs`, P:177-184).
 * Gốc `.wi-root` của stylesheet scoped (ADR-0114); header của prototype nằm trong AppShell (OQ-5).
 *
 * Tab vừa là nav vừa là stepper (AD-12): bước 2/3 tới được khi phiếu đã gửi cho Oshin số (status ≠ draft);
 * tab chưa tới được `aria-disabled`, kiểu chữ không đổi (bảng lệch #10); ←/→ chuyển tab (ARIA tabs). Mở thẳng
 * URL của bước chưa tới ⇒ về bước 1; phiếu đã chuyển đi (không còn sửa được) ⇒ sang trang chi tiết (OQ-15), riêng
 * phiếu rút vì "Dùng quy trình có sẵn" ⇒ sang quy trình đó (AD-29).
 *
 * Trạng thái Portal (Spinner / ErrorNote / NoPermission / NotFoundPage) render NGOÀI `.wi-root`: khối trả
 * nền của work-intake.css tắt margin/padding/border của utility Tailwind bên trong gốc (hệ quả của ADR-0114).
 */
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import "@/styles/work-intake.css";
import { ErrorNote, Spinner } from "@/components/ui";
import { NoPermission } from "@/components/NoPermission";
import { NotFoundPage } from "@/pages/NotFound";
import { WorkIntakeOverview, WORK_INTAKE_NEW_PATH } from "@/components/workIntake/WorkIntakeOverview";
import { StoryForm } from "@/components/workIntake/StoryForm";
import { QuestionsView } from "@/components/workIntake/QuestionsView";
import { SixClearForm } from "@/components/workIntake/SixClearForm";
import { useWorkIntakeDraft, type WorkIntakeDraft } from "@/components/workIntake/useWorkIntakeDraft";
import { SUBMITTER_EDITABLE, workflowRefPath } from "@/components/workIntake/workIntakeModel";
import { ApiError } from "@/lib/http";
import { formatApiError } from "@/lib/teachErrors";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeStatus } from "@/lib/workIntakeTypes";

export type WorkIntakeView = "home" | "story" | "questions" | "six-clear";

const MSG = defineMessages({
  brand: { id: "work.intake.shell.brand", defaultMessage: "AgentOS", description: "Tên sản phẩm ở đầu khung (P:178; 'AgentOS' theo OQ-18)" },
  section: { id: "work.intake.shell.section", defaultMessage: "/ Đăng ký Oshin số", description: "Tên màn sau tên sản phẩm (P:178)" },
  tabHome: { id: "work.intake.shell.tab.home", defaultMessage: "Tổng quan", description: "Tab (P:180)" },
  tabStory: { id: "work.intake.shell.tab.story", defaultMessage: "1. Kể việc", description: "Tab bước 1 (P:181)" },
  tabAsk: { id: "work.intake.shell.tab.ask", defaultMessage: "2. Oshin số hỏi lại", description: "Tab bước 2 (P:182)" },
  tabRo: { id: "work.intake.shell.tab.ro", defaultMessage: "3. Phiếu 6 RÕ", description: "Tab bước 3 (P:183)" },
  loading: { id: "work.intake.shell.loading", defaultMessage: "Đang mở phiếu…", description: "Đang tải phiếu đăng ký" },
  loadFailed: { id: "work.intake.shell.load-failed", defaultMessage: "Chưa mở được phiếu.", description: "Lỗi tải phiếu đăng ký" },
});

const TABS: { view: WorkIntakeView; label: keyof typeof MSG }[] = [
  { view: "home", label: "tabHome" }, { view: "story", label: "tabStory" },
  { view: "questions", label: "tabAsk" }, { view: "six-clear", label: "tabRo" },
];


/** Đường của từng bước (T-22 khai route đúng các đường này). */
export function workIntakePath(view: WorkIntakeView, intakeId: string | null): string {
  if (view === "home") return "/work-intake";
  if (intakeId === null) return WORK_INTAKE_NEW_PATH;
  return `/work-intake/${encodeURIComponent(intakeId)}/${view === "story" ? "story" : view}`;
}

function reachable(view: WorkIntakeView, status: WorkIntakeStatus | null): boolean {
  if (view === "home" || view === "story") return true;
  return status !== null && status !== "draft";
}

function Frame({ view, status, intakeId, children }: { view: WorkIntakeView; status: WorkIntakeStatus | null; intakeId: string | null; children: ReactNode }) {
  const navigate = useNavigate();
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const i = TABS.findIndex((x) => x.view === view);
    const n = (i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length;
    tabs.current[n]?.focus();
    e.preventDefault();
  };
  return (
    <div className="wi-root">
      <header>
        <div className="wi-wrap wi-hd">
          <div className="wi-brand">{t(MSG.brand)} <span>{t(MSG.section)}</span></div>
          <div className="wi-tabs" role="tablist" onKeyDown={onKey}>
            {TABS.map((tab, i) => {
              const ok = reachable(tab.view, status);
              return (
                <button
                  key={tab.view} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`wi-tab-${tab.view}`}
                  aria-selected={tab.view === view} aria-disabled={ok ? undefined : true} tabIndex={tab.view === view ? 0 : -1}
                  onClick={() => { if (ok && tab.view !== view) navigate(workIntakePath(tab.view, intakeId)); }}
                >
                  {t(MSG[tab.label])}
                </button>
              );
            })}
          </div>
        </div>
      </header>
      <div className="wi-wrap" role="tabpanel" aria-labelledby={`wi-tab-${view}`}>{children}</div>
    </div>
  );
}

function DraftView({ view, intakeId, onCreated }: {
  view: Exclude<WorkIntakeView, "home">; intakeId: string | null; onCreated: (id: string) => void;
}) {
  const navigate = useNavigate();
  const draft: WorkIntakeDraft = useWorkIntakeDraft({
    intakeId,
    onCreated: (id) => { onCreated(id); navigate(workIntakePath(view, id), { replace: true }); },
  });
  const { state, loading, loadError } = draft;
  const id = intakeId ?? state.intakeId;
  const knownStatus = state.status;
  // Rút phiếu vì "Dùng quy trình có sẵn" (AD-29) ⇒ dẫn tới quy trình đó (§Design kiểm trùng); MỘT chỗ điều hướng.
  const reuse = knownStatus === "withdrawn" && state.duplicateAck?.choice === "use_existing"
    ? workflowRefPath(state.duplicateAck.target_ref) : null;
  useEffect(() => {
    if (loading || loadError || id === null || knownStatus === null) return;
    if (!SUBMITTER_EDITABLE.includes(knownStatus)) navigate(reuse ?? `/work-intake/${encodeURIComponent(id)}`, { replace: true });
    else if (!reachable(view, knownStatus)) navigate(workIntakePath("story", id), { replace: true });
  }, [loading, loadError, id, knownStatus, view, navigate, reuse]);

  if (loadError instanceof ApiError && loadError.status === 404) return <NotFoundPage />;
  if (loadError instanceof ApiError && loadError.status === 403) return <NoPermission capability="work_intake.submit" />;
  if (loadError) return <ErrorNote message={formatApiError(loadError, t(MSG.loadFailed))} />;
  if (loading || (intakeId !== null && state.intakeId === null)) return <Spinner label={t(MSG.loading)} />;
  return (
    <Frame view={view} status={state.status} intakeId={id}>
      {view === "story" && <StoryForm draft={draft} />}
      {view === "questions" && <QuestionsView draft={draft} />}
      {view === "six-clear" && <SixClearForm draft={draft} />}
    </Frame>
  );
}

/** Một trang cho cả 4 view; route của T-22 truyền `view` + `intakeId` (từ `useParams`). */
export function WorkIntakeShell({ view, intakeId = null }: { view: WorkIntakeView; intakeId?: string | null }) {
  if (view === "home") {
    return (
      <Frame view="home" status={null} intakeId={null}>
        <WorkIntakeOverview />
      </Frame>
    );
  }
  return <DraftSession view={view} intakeId={intakeId} />;
}

/**
 * Một phiên sửa = một bản `DraftView` (một reducer). Đổi sang phiếu KHÁC ⇒ phiên mới (dựng lại). Riêng `/new` → `/:id`
 * do chính phiên này tạo phiếu (`onCreated`) vẫn là phiên cũ: dựng lại ở đó bỏ mất lời kể chưa lưu và nạp lại bản
 * đọc cũ của phiếu vừa tạo (#3237).
 */
function DraftSession({ view, intakeId }: { view: Exclude<WorkIntakeView, "home">; intakeId: string | null }) {
  const [session, setSession] = useState({ gen: 0, intakeId, created: null as string | null });
  if (session.intakeId !== intakeId) {
    const adopted = session.intakeId === null && intakeId !== null && intakeId === session.created;
    setSession({ gen: adopted ? session.gen : session.gen + 1, intakeId, created: null });
  }
  return (
    <DraftView key={session.gen} view={view} intakeId={intakeId}
      onCreated={(id) => setSession((s) => ({ ...s, created: id }))} />
  );
}
