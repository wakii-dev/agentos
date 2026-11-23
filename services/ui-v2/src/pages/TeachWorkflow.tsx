/**
 * Dạy việc — `/workflows/new` và `/workflows/new/:sessionId` (spec v3-teach-byot
 * O-1 · O-2 · O-7).
 *
 * Hội thoại là bề mặt CHÍNH (cột trái), bản nháp + chạy thử + kích hoạt ở cột
 * phải. Mã phiên nằm trên URL nên F5 / Back-Forward không mất việc đang làm —
 * cùng quy ước với `/workflows/:id`, và là thứ cho phép quay lại đúng phiên sau
 * khi mở biểu mẫu.
 *
 * "Xem chi tiết" mở **wizard hiện có** (`components/wizard/WizardFlow`) trên CÙNG
 * phiên, như biểu mẫu dự phòng (O-2) — không dựng bề mặt sửa thứ hai (rules §3.5).
 * Đóng biểu mẫu ⇒ nạp lại bản nháp ⇒ hội thoại thấy ngay thay đổi vừa sửa.
 *
 * Tên route tiếng Anh kebab-case, nhãn hiển thị tiếng Việt (rules §13.1).
 */
import { useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { Button, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { WizardFlow } from "@/components/wizard/WizardFlow";
import { TeachActivatePanel } from "@/components/teach/TeachActivatePanel";
import { TeachChatPanel } from "@/components/teach/TeachChatPanel";
import { TeachDeviceStepsPanel } from "@/components/teach/TeachDeviceStepsPanel";
import { TeachDraftPanel } from "@/components/teach/TeachDraftPanel";
import { TeachFileDrop } from "@/components/teach/TeachFileDrop";
import { TeachLessonPanel } from "@/components/teach/TeachLessonPanel";
import { TeachSessionUnavailable } from "@/components/teach/TeachSessionUnavailable";
import { TeachRulesPanel } from "@/components/teach/TeachRulesPanel";
import { activationReadiness } from "@/components/teach/teachDraftModel";
import { draftNotifyStepIds, draftRelativeDefaults } from "@/components/teach/teachActivationFollowUp";
import { useTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { useTeachSession } from "@/components/teach/useTeachSession";
import { coworkTeachLink } from "@/lib/deviceStepApi";
import { isValidSessionId } from "@/lib/sessionId";
import { defineMessages, t } from "@/lib/i18n";
import { SHELL_PAGE_HEIGHT_CLASS } from "@/lib/shellLayout";

const MSG = defineMessages({
  title: { id: "teach.teach-workflow-page.title", defaultMessage: "Dạy việc", description: "Tiêu đề trang Dạy việc" },
  desc: { id: "teach.teach-workflow-page.desc", defaultMessage: "Kể việc bạn làm hằng ngày bằng lời, kéo file mẫu vào. Hệ thống dựng bản nháp để bạn xem lại, chạy thử, rồi giao cho một nhân viên số phụ trách.", description: "Mô tả trang Dạy việc" },
  openCowork: { id: "teach.teach-workflow-page.open-cowork", defaultMessage: "Mở trên Cowork", description: "Liên kết mở phiên dạy trên app Cowork" },
  drafts: { id: "teach.teach-workflow-page.drafts", defaultMessage: "Bản nháp đang dở", description: "Nút mở danh sách bản nháp đang dở" },
  syncClosed: { id: "teach.teach-workflow-page.sync-closed", defaultMessage: "Đã ngắt đồng bộ với Cowork (phiên không còn đọc được hoặc phiên đăng nhập hết hạn) — tải lại trang để tiếp tục.", description: "Lỗi khi mất đồng bộ với Cowork" },
  loading: { id: "teach.teach-workflow-page.loading", defaultMessage: "Đang mở phiên dạy việc…", description: "Spinner khi mở phiên dạy việc" },
});

export function TeachWorkflowPage() {
  const navigate = useNavigate();
  const { sessionId } = useParams<{ sessionId?: string }>();
  // Biểu mẫu dự phòng mở/đóng — trạng thái tạm của giao diện, không phải dữ liệu bền.
  const [formOpen, setFormOpen] = useState(false);

  const teach = useTeachSession({
    sessionId: sessionId ?? null,
    onSessionCreated: (created) => navigate(`/workflows/new/${encodeURIComponent(created)}`, { replace: true }),
    onActivated: (workflowId) => navigate(`/workflows/${encodeURIComponent(workflowId)}`),
  });
  const { state } = teach;
  const deviceActions = useTeachDeviceSteps({
    sessionId: sessionId ?? state.sessionId,
    state,
    dispatch: teach.dispatch,
    refreshDraft: teach.refreshDraft,
  });

  // Mã phiên rác trên URL → về trang dạy việc trắng (không gọi API với mã sai).
  if (sessionId !== undefined && !isValidSessionId(sessionId)) {
    return <Navigate to="/workflows/new" replace />;
  }

  // Phiên mở không được (403/404/lỗi tải) và chưa có bản nháp nào ⇒ MỘT bề mặt lỗi thay cả trang: không dựng chat/panel
  // trống trông như phiên mới, không lặp cùng lỗi ở hai nơi (#1704).
  if (sessionId !== undefined && teach.draftError && state.draft === null) {
    return (
      <div className="flex flex-col">
        <PageHeader title={t(MSG.title)} desc={t(MSG.desc)} />
        <TeachSessionUnavailable
          status={teach.draftErrorStatus}
          message={teach.draftError}
          onBack={() => navigate("/workflows/drafts")}
          onRetry={teach.refreshDraft}
        />
      </div>
    );
  }

  // Biểu mẫu dự phòng chiếm toàn trang (wizard có shell riêng của nó).
  if (formOpen && sessionId) {
    return (
      <WizardFlow
        teach={teach}
        sessionId={sessionId}
        onExit={() => {
          setFormOpen(false);
          // Sửa ở biểu mẫu đã ghi vào phiên ⇒ nạp lại để hội thoại kế thừa (O-2).
          teach.refreshDraft();
        }}
      />
    );
  }

  const currentSession = sessionId ?? state.sessionId;
  const coworkLink = currentSession ? coworkTeachLink(currentSession) : null;
  const readiness = activationReadiness({
    draft: state.draft,
    trial: state.trial,
    trialStale: state.trialStale,
  });

  return (
    <div className={`flex flex-col ${SHELL_PAGE_HEIGHT_CLASS} lg:overflow-hidden`}>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={(
          <div className="flex items-center gap-3">
            {/* Scheme NGOÀI (app Cowork) — anchor thường, không phải điều hướng trong app (§3.7). */}
            {coworkLink && <a className="text-sm font-semibold text-accent underline" href={coworkLink}>{t(MSG.openCowork)}</a>}
            <Button variant="ghost" onClick={() => navigate("/workflows/drafts")}>{t(MSG.drafts)}</Button>
          </div>
        )}
      />

      {teach.draftError && <div className="mb-4"><ErrorNote message={teach.draftError} /></div>}
      {teach.state.sync.closed && (
        <div className="mb-4"><ErrorNote message={t(MSG.syncClosed)} /></div>
      )}
      {teach.loadingDraft && <div className="mb-4"><Spinner label={t(MSG.loading)} /></div>}

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:overflow-hidden">
        <div className="flex min-h-0 min-w-0 flex-col gap-4 lg:overflow-hidden">
          <div className="min-h-0 flex-1 lg:overflow-hidden">
            <TeachChatPanel
              turns={state.turns}
              sending={state.sending}
              pendingQuestion={state.pendingQuestion}
              suggestions={state.suggestions}
              toolNote={state.toolNote}
              canUndo={state.undoTurnId !== null}
              error={state.error}
              onSend={teach.sendMessage}
              onUndo={teach.undoLastTurn}
            />
          </div>
          <div className="shrink-0">
            <TeachFileDrop
              samples={state.samples}
              busy={state.uploading}
              onFiles={teach.uploadSamples}
            />
          </div>
        </div>

        <div className="flex min-h-0 min-w-0 flex-col gap-4 scrollbar-ui lg:overflow-y-auto lg:pr-1">
          {/* Dạy từng bước (teach-compose-v2): chỉ phiên dạy theo vòng mới có bài dạy — phiên
              khác server trả 404 ⇒ khung tự ẩn. State nằm trong teachReducer (INV-1). */}
          <TeachLessonPanel
            sessionId={currentSession}
            lesson={state.lesson}
            dispatch={teach.dispatch}
            onSay={teach.sendMessage}
            chatBusy={state.sending}
          />
          <TeachDraftPanel
            draft={state.draft}
            trial={state.trial}
            trialStale={state.trialStale}
            trialRunning={state.trialRunning}
            trialError={state.trialError}
            onRunTrial={teach.runTrial}
            onOpenForm={() => setFormOpen(true)}
          />
          <TeachDeviceStepsPanel state={state} actions={deviceActions} />
          <TeachRulesPanel draft={state.draft} />
          <TeachActivatePanel
            form={state.form}
            onFormChange={(patch) => teach.dispatch({ type: "FORM_CHANGED", patch })}
            owners={teach.owners}
            hasNotifyStep={draftNotifyStepIds(state.draft).length > 0}
            blockedReason={readiness.ready ? "" : readiness.reason}
            formSaveError={state.formSaveError}
            activating={state.activating}
            activateError={state.activateError}
            onActivate={teach.activate}
            held={state.held}
            onPublishHeld={teach.publishHeld}
            previewInputs={draftRelativeDefaults(state.draft)}
          />
        </div>
      </div>
    </div>
  );
}
