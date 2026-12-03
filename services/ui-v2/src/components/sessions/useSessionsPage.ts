/**
 * Data/adapter seam của trang Phiên (bám useSessionsPage của v1). Sở hữu toàn bộ
 * query ["sessions"] + ["portal-catalog"], mọi mutation (rename/transfer/revoke/probe),
 * flow tạo phiên + chụp browser, đăng nhập lại (re-login → inheritSessionBindings), và
 * flow khắc phục (?remediation=). Trang Sessions.tsx chỉ render seam này (component mỏng).
 */
import { useCallback, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import type { ProbeOutcome, SessionItem, StartSessionResponse } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";
import { normalizeProbe, resolveBrowserWsUrl } from "./sessionsModel";

const MSG = defineMessages({
  captureOpenError: { id: "work.sessions.capture.open-error", defaultMessage: "Không mở được màn chụp trình duyệt. Thử lại.", description: "Lỗi khi không mở được màn chụp trình duyệt cho phiên mới" },
  captureSaveError: { id: "work.sessions.capture.save-error", defaultMessage: "Lưu phiên thất bại. Kiểm tra kết nối rồi thử lại.", description: "Lỗi khi lưu phiên đăng nhập vừa chụp" },
  reloginError: { id: "work.sessions.capture.relogin-error", defaultMessage: "Không mở được phiên đăng nhập lại. Thử lại.", description: "Lỗi khi không mở được phiên đăng nhập lại" },
});

const SESSIONS_KEY = ["sessions"] as const;

/** Phiên trình duyệt đang chụp (mode 'new' hoặc 're-login' kèm id phiên cũ). */
export interface CaptureSession {
  sessionId: string;
  wsUrl: string;
  targetUrl: string;
  mode: "new" | "relogin";
  prevId?: string;
}

export function useSessionsPage() {
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const remediationId = searchParams.get("remediation") ?? "";

  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [capture, setCapture] = useState<CaptureSession | null>(null);
  const [captureError, setCaptureError] = useState<string | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<SessionItem | null>(null);
  const [transferTarget, setTransferTarget] = useState<SessionItem | null>(null);
  const [renameTarget, setRenameTarget] = useState<SessionItem | null>(null);
  const [probeResults, setProbeResults] = useState<Record<string, ProbeOutcome>>({});
  const [reloggingId, setReloggingId] = useState<string | null>(null);
  const captureBusyRef = useRef(false);

  const sessionsQuery = useQuery({
    queryKey: SESSIONS_KEY,
    queryFn: () => api.listSessions(false),
  });
  const catalogQuery = useQuery({
    queryKey: ["portal-catalog"],
    queryFn: () => api.portalCatalog(),
    staleTime: 5 * 60_000,
  });

  const invalidateSessions = useCallback(
    () => qc.invalidateQueries({ queryKey: SESSIONS_KEY }),
    [qc],
  );

  // ── Mutations ───────────────────────────────────────────────────────────────
  const revoke = useMutation({
    mutationFn: (id: string) => api.revokeSession(id),
    onSuccess: () => {
      setRevokeTarget(null);
      void invalidateSessions();
    },
  });
  const transfer = useMutation({
    mutationFn: ({ id, newOwner }: { id: string; newOwner: string }) =>
      api.transferSessionOwner(id, newOwner),
    onSuccess: () => {
      setTransferTarget(null);
      void invalidateSessions();
    },
  });
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => api.renameSession(id, name),
    onSuccess: () => {
      setRenameTarget(null);
      void invalidateSessions();
    },
  });
  const probe = useMutation({
    mutationFn: (id: string) => api.probeSession(id),
    onSuccess: (res, id) => {
      const outcome = normalizeProbe(res);
      setProbeResults((m) => ({ ...m, [id]: outcome }));
      // dead/alive là phán quyết dứt khoát → refresh để badge hội tụ với portal.
      if (outcome.status === "alive" || outcome.status === "dead") void invalidateSessions();
    },
    onError: (_e, id) => {
      setProbeResults((m) => ({ ...m, [id]: { status: "error" } }));
    },
  });

  // ── Tạo phiên / chụp browser ──────────────────────────────────────────────────
  /** WS chụp chỉ xác thực bằng vé ngắn hạn của đúng phiên (TD-0148); lỗi vé ⇒ ném lên. */
  const ticketedWsUrl = useCallback(async (sessionId: string, browserWsUrl: string) => {
    const { ticket } = await api.sessionBrowserTicket(sessionId);
    return resolveBrowserWsUrl(browserWsUrl, ticket);
  }, []);

  const onStarted = useCallback(
    async (r: StartSessionResponse) => {
      setNewSessionOpen(false);
      setCaptureError(null);
      void invalidateSessions();
      try {
        setCapture({
          sessionId: r.session_id,
          wsUrl: await ticketedWsUrl(r.session_id, r.browser_ws_url),
          targetUrl: r.target_url,
          mode: "new",
        });
      } catch {
        setCaptureError(t(MSG.captureOpenError));
      }
    },
    [invalidateSessions, ticketedWsUrl],
  );

  const closeCapture = useCallback(() => {
    setCapture(null);
    setReloggingId(null);
    setCaptureError(null);
  }, []);

  /**
   * Chốt chụp phiên: nhận `state` (cookie thật từ WS {type:'captured'}) → persist qua
   * REST captureSession; nếu là đăng nhập lại → inheritSessionBindings từ phiên cũ.
   * Cuối cùng invalidate + đóng màn chụp.
   */
  const finalizeCapture = useCallback(
    async (state: unknown) => {
      const bs = capture;
      if (!bs || captureBusyRef.current) return;
      captureBusyRef.current = true;
      setCaptureError(null);
      try {
        await api.captureSession(bs.sessionId, state);
        if (bs.mode === "relogin" && bs.prevId) {
          await api.inheritSessionBindings(bs.sessionId, bs.prevId);
        }
        await invalidateSessions();
        setReloggingId(null);
        setCapture(null);
      } catch {
        setCaptureError(t(MSG.captureSaveError));
      } finally {
        captureBusyRef.current = false;
      }
    },
    [capture, invalidateSessions],
  );

  // ── Đăng nhập lại (re-login → tạo phiên mới, kế thừa ràng buộc khi chụp xong) ───
  const onReLogin = useCallback(
    async (s: SessionItem) => {
      if (reloggingId) return; // một re-login tại một thời điểm (tránh sinh phiên trùng)
      setReloggingId(s.session_id);
      setCaptureError(null);
      try {
        const r = await api.startSession({
          source_system: s.source_system ?? "",
          target_url: s.target_url,
          entity: s.entity ?? null,
          name: s.name,
        });
        void invalidateSessions();
        setCapture({
          sessionId: r.session_id,
          wsUrl: await ticketedWsUrl(r.session_id, r.browser_ws_url),
          targetUrl: r.target_url ?? s.target_url ?? "",
          mode: "relogin",
          prevId: s.session_id,
        });
      } catch {
        setReloggingId(null);
        setCaptureError(t(MSG.reloginError));
      }
    },
    [reloggingId, invalidateSessions, ticketedWsUrl],
  );

  // ── Khắc phục (?remediation=) ──────────────────────────────────────────────────
  const dismissRemediation = useCallback(() => {
    const next = new URLSearchParams(searchParams);
    next.delete("remediation");
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams]);

  return {
    // queries
    sessions: sessionsQuery.data ?? [],
    isLoading: sessionsQuery.isLoading,
    error: sessionsQuery.error,
    refetch: () => { void sessionsQuery.refetch(); },
    catalog: catalogQuery.data ?? [],
    catalogLoading: catalogQuery.isLoading,
    // remediation
    remediationId,
    dismissRemediation,
    // create + capture
    newSessionOpen,
    openNewSession: () => setNewSessionOpen(true),
    closeNewSession: () => setNewSessionOpen(false),
    onStarted,
    capture,
    captureError,
    finalizeCapture,
    closeCapture,
    // per-session actions
    probeResults,
    probeSession: (s: SessionItem) => probe.mutate(s.session_id),
    isProbing: (s: SessionItem) => probe.isPending && probe.variables === s.session_id,
    isRelogging: (s: SessionItem) => reloggingId === s.session_id,
    onReLogin,
    // revoke
    revokeTarget,
    revokePending: revoke.isPending,
    requestRevoke: (s: SessionItem) => setRevokeTarget(s),
    cancelRevoke: () => setRevokeTarget(null),
    confirmRevoke: () => {
      if (revokeTarget) revoke.mutate(revokeTarget.session_id);
    },
    // transfer
    transferTarget,
    transferPending: transfer.isPending,
    requestTransfer: (s: SessionItem) => setTransferTarget(s),
    cancelTransfer: () => setTransferTarget(null),
    confirmTransfer: (newOwner: string) => {
      if (transferTarget) transfer.mutate({ id: transferTarget.session_id, newOwner });
    },
    // rename
    renameTarget,
    renamePending: rename.isPending,
    requestRename: (s: SessionItem) => setRenameTarget(s),
    cancelRename: () => setRenameTarget(null),
    confirmRename: (name: string) => {
      if (renameTarget) rename.mutate({ id: renameTarget.session_id, name });
    },
  };
}
