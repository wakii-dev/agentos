/**
 * Trang "Phiên đăng nhập portal" (v2) — approximate UI + giữ nguyên logic của v1
 * bằng primitive v2. Component mỏng: mọi query/mutation/state sống trong
 * useSessionsPage; trang chỉ compose danh sách thẻ + dialog + màn chụp + khắc phục.
 * Data CHỈ qua @/lib/api (/v2/*). Style CHỈ semantic token.
 */
import { PageFrame } from "@/components/PageFrame";
import { useMemo } from "react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { useSessionsPage } from "@/components/sessions/useSessionsPage";
import { SessionCard } from "@/components/sessions/SessionCard";
import { sessionTitleCodes } from "@/components/sessions/sessionsModel";
import {
  RenameSessionDialog,
  RevokeSessionDialog,
  TransferOwnerDialog,
} from "@/components/sessions/SessionDialogs";
import { NewSessionPanel } from "@/components/sessions/NewSessionPanel";
import { LiveBrowserCapture } from "@/components/sessions/LiveBrowserCapture";
import { RemediationPanel } from "@/components/sessions/RemediationPanel";
import { Modal } from "@/components/sessions/Modal";
import { defineMessages, t } from "@/lib/i18n";
import type { SessionItem } from "@/lib/types";

const MSG = defineMessages({
  title: { id: "work.sessions.page.title", defaultMessage: "Phiên đăng nhập portal", description: "Tiêu đề trang phiên đăng nhập cổng web" },
  desc: { id: "work.sessions.page.desc", defaultMessage: "Các phiên đăng nhập cổng web đã lưu. Kiểm tra, đăng nhập lại, hoặc thu hồi khi không dùng nữa.", description: "Mô tả trang phiên đăng nhập" },
  newSession: { id: "work.sessions.page.new-session", defaultMessage: "Tạo phiên mới", description: "Nút tạo phiên đăng nhập mới" },
  loading: { id: "work.sessions.page.loading", defaultMessage: "Đang tải danh sách phiên…", description: "Spinner khi tải danh sách phiên" },
  loadError: { id: "work.sessions.page.load-error", defaultMessage: "Không tải được danh sách phiên.", description: "Lỗi tải danh sách phiên" },
  emptyTitle: { id: "work.sessions.page.empty-title", defaultMessage: "Chưa có phiên nào", description: "Tiêu đề trạng thái rỗng" },
  emptyHint: { id: "work.sessions.page.empty-hint", defaultMessage: "Bấm Tạo phiên mới để đăng nhập vào một cổng.", description: "Gợi ý trạng thái rỗng (nhắc nút Tạo phiên mới)" },
  captureTitle: { id: "work.sessions.page.capture-title", defaultMessage: "Đăng nhập & chụp phiên", description: "Tiêu đề hộp thoại đăng nhập và chụp phiên" },
});

export function SessionsPage() {
  const page = useSessionsPage();
  const titleCodes = useMemo(() => sessionTitleCodes(page.sessions, page.catalog), [page.sessions, page.catalog]);

  return (
    <PageFrame head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={<Button onClick={page.openNewSession}>{t(MSG.newSession)}</Button>}
      />
      </>
    )}>

      {page.remediationId && (
        <RemediationPanel
          remediationId={page.remediationId}
          sessions={page.sessions}
          onCaptureNew={page.openNewSession}
          onDismiss={page.dismissRemediation}
        />
      )}

      {page.isLoading && <Spinner label={t(MSG.loading)} />}
      {page.error && <ErrorNote message={t(MSG.loadError)} onRetry={page.refetch} />}
      {/* Lỗi mở màn chụp (vd không mint được vé WS — TD-0148) khi modal chụp chưa mở. */}
      {page.captureError && !page.capture && <ErrorNote message={page.captureError} />}
      {!page.isLoading && !page.error && page.sessions.length === 0 && (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      )}

      <div className="grid gap-3">
        {page.sessions.map((s: SessionItem) => (
          <SessionCard
            key={s.session_id}
            session={s}
            catalog={page.catalog}
            probeOutcome={page.probeResults[s.session_id] ?? null}
            isProbing={page.isProbing(s)}
            isRelogging={page.isRelogging(s)}
            titleCode={titleCodes.get(s.session_id)}
            onRename={page.requestRename}
            onTransfer={page.requestTransfer}
            onRevoke={page.requestRevoke}
            onProbe={page.probeSession}
            onReLogin={page.onReLogin}
          />
        ))}
      </div>

      <NewSessionPanel
        open={page.newSessionOpen}
        onClose={page.closeNewSession}
        catalog={page.catalog}
        catalogLoading={page.catalogLoading}
        onStarted={page.onStarted}
      />

      <Modal
        open={!!page.capture}
        onClose={page.closeCapture}
        title={t(MSG.captureTitle)}
        size="lg"
      >
        {page.captureError && (
          <div className="mb-3">
            <ErrorNote message={page.captureError} />
          </div>
        )}
        {page.capture && (
          <LiveBrowserCapture
            wsUrl={page.capture.wsUrl}
            targetUrl={page.capture.targetUrl}
            onCaptured={page.finalizeCapture}
          />
        )}
      </Modal>

      <RenameSessionDialog
        target={page.renameTarget}
        pending={page.renamePending}
        onClose={page.cancelRename}
        onConfirm={page.confirmRename}
      />
      <TransferOwnerDialog
        target={page.transferTarget}
        pending={page.transferPending}
        onClose={page.cancelTransfer}
        onConfirm={page.confirmTransfer}
      />
      <RevokeSessionDialog
        target={page.revokeTarget}
        pending={page.revokePending}
        onClose={page.cancelRevoke}
        onConfirm={page.confirmRevoke}
      />
    </PageFrame>
  );
}
