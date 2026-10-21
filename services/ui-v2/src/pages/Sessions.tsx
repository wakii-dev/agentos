/**
 * Trang "Phiên đăng nhập portal" (v2) — approximate UI + giữ nguyên logic của v1
 * bằng primitive v2. Component mỏng: mọi query/mutation/state sống trong
 * useSessionsPage; trang chỉ compose danh sách thẻ + dialog + màn chụp + khắc phục.
 * Data CHỈ qua @/lib/api (/v2/*). Style CHỈ semantic token.
 */
import { Button, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { useSessionsPage } from "@/components/sessions/useSessionsPage";
import { SessionCard } from "@/components/sessions/SessionCard";
import {
  RenameSessionDialog,
  RevokeSessionDialog,
  TransferOwnerDialog,
} from "@/components/sessions/SessionDialogs";
import { NewSessionPanel } from "@/components/sessions/NewSessionPanel";
import { LiveBrowserCapture } from "@/components/sessions/LiveBrowserCapture";
import { RemediationPanel } from "@/components/sessions/RemediationPanel";
import { Modal } from "@/components/sessions/Modal";
import type { SessionItem } from "@/lib/types";

export function SessionsPage() {
  const page = useSessionsPage();

  return (
    <div>
      <PageHeader
        title="Phiên đăng nhập portal"
        desc="Các phiên đăng nhập cổng web đã lưu. Kiểm tra, đăng nhập lại, hoặc thu hồi khi không dùng nữa."
        actions={<Button onClick={page.openNewSession}>Tạo phiên mới</Button>}
      />

      {page.remediationId && (
        <RemediationPanel
          remediationId={page.remediationId}
          sessions={page.sessions}
          onCaptureNew={page.openNewSession}
          onDismiss={page.dismissRemediation}
        />
      )}

      {page.isLoading && <Spinner label="Đang tải danh sách phiên…" />}
      {page.error && <ErrorNote message="Không tải được danh sách phiên." />}
      {/* Lỗi mở màn chụp (vd không mint được vé WS — TD-0148) khi modal chụp chưa mở. */}
      {page.captureError && !page.capture && <ErrorNote message={page.captureError} />}
      {!page.isLoading && !page.error && page.sessions.length === 0 && (
        <EmptyState title="Chưa có phiên nào" hint="Bấm Tạo phiên mới để đăng nhập vào một cổng." />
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
        title="Đăng nhập & chụp phiên"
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
    </div>
  );
}
