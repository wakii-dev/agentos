/**
 * Thẻ (tile) một phiên đăng nhập — tên, cổng, entity, badge trạng thái, hạn dùng,
 * số quy trình dùng, kết quả probe, và các nút thao tác. Presentational thuần: mọi
 * mutation/khoá pending do useSessionsPage sở hữu (bám seam của v1 SessionsTile).
 */
import { Pencil, RotateCw, ShieldCheck, Trash2, UserCog, Workflow } from "lucide-react";
import { Badge, Button, Card } from "@/components/ui";
import { cn, fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import type { PortalCatalogItem, ProbeOutcome, SessionItem } from "@/lib/types";
import {
  isSessionExpired,
  portalDisplayName,
  probeStatusCls,
  probeStatusText,
  sessionExpiryText,
  sessionTitle,
  sessionStatusCls,
  sessionStatusLabel,
} from "./sessionsModel";

const MSG = defineMessages({
  expiresAt: { id: "work.sessions.card.expires-at", defaultMessage: "Hết hạn: {when}", description: "Mốc hết hạn của phiên; {when} là ngày giờ đã định dạng" },
  wfCount: { id: "work.sessions.card.workflow-count", defaultMessage: "{count, plural, other {{count} quy trình}} dùng", description: "Số quy trình đang dùng phiên này; {count} là số" },
  probe: { id: "work.sessions.card.probe", defaultMessage: "Kiểm tra: {result}", description: "Kết quả kiểm tra phiên; {result} là nhãn kết quả" },
  renameAria: { id: "work.sessions.card.rename-aria", defaultMessage: "Đổi tên phiên", description: "aria-label nút đổi tên phiên" },
  rename: { id: "work.sessions.card.rename", defaultMessage: "Đổi tên", description: "Tooltip nút đổi tên phiên" },
  transferAria: { id: "work.sessions.card.transfer-aria", defaultMessage: "Chuyển chủ phiên", description: "aria-label nút chuyển chủ sở hữu phiên" },
  transfer: { id: "work.sessions.card.transfer", defaultMessage: "Chuyển chủ", description: "Tooltip nút chuyển chủ sở hữu phiên" },
  probeAria: { id: "work.sessions.card.probe-aria", defaultMessage: "Kiểm tra phiên còn đăng nhập", description: "aria-label nút kiểm tra phiên còn đăng nhập" },
  probeTitle: { id: "work.sessions.card.probe-title", defaultMessage: "Kiểm tra", description: "Tooltip nút kiểm tra phiên" },
  relogin: { id: "work.sessions.card.relogin", defaultMessage: "Đăng nhập lại", description: "Nút đăng nhập lại để làm mới phiên" },
  opening: { id: "work.sessions.card.opening", defaultMessage: "Đang mở…", description: "Nút đăng nhập lại khi đang mở" },
  deleteAria: { id: "work.sessions.card.delete-aria", defaultMessage: "Xóa phiên", description: "aria-label nút xoá phiên đã hết hạn" },
  revokeAria: { id: "work.sessions.card.revoke-aria", defaultMessage: "Thu hồi phiên", description: "aria-label nút thu hồi phiên" },
  delete: { id: "work.sessions.card.delete", defaultMessage: "Xóa", description: "Tooltip nút xoá phiên" },
  revoke: { id: "work.sessions.card.revoke", defaultMessage: "Thu hồi", description: "Tooltip nút thu hồi phiên" },
});

export function SessionCard({
  session,
  catalog,
  probeOutcome,
  isProbing,
  isRelogging,
  titleCode,
  onRename,
  onTransfer,
  onRevoke,
  onProbe,
  onReLogin,
}: {
  session: SessionItem;
  catalog: PortalCatalogItem[];
  probeOutcome: ProbeOutcome | null;
  isProbing: boolean;
  isRelogging: boolean;
  /** Đuôi phân biệt khi tiêu đề trùng thẻ khác (sessionTitleCodes, #1750). */
  titleCode?: string;
  onRename: (s: SessionItem) => void;
  onTransfer: (s: SessionItem) => void;
  onRevoke: (s: SessionItem) => void;
  onProbe: (s: SessionItem) => void;
  onReLogin: (s: SessionItem) => void;
}) {
  const portal = portalDisplayName(session.source_system, catalog);
  const expired = isSessionExpired(session);
  const expiry = sessionExpiryText(session);
  const wfCount = session.bound_workflow_count ?? session.bound_workflows?.length ?? 0;
  const title = sessionTitle(session, portal, titleCode);

  return (
    <Card className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="truncate font-medium text-ink" data-i18n="user-content">{title}</h2>
          <Badge className={sessionStatusCls(session.status)}>
            {sessionStatusLabel(session.status)}
          </Badge>
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          <span>{portal}</span>
          {session.entity && <span>· {session.entity}</span>}
          {session.target_url && (
            <a
              href={session.target_url}
              target="_blank"
              rel="noreferrer noopener"
              className="text-accent hover:underline"
            >
              {session.target_url.replace(/^https?:\/\//, "")}
            </a>
          )}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          {expiry && <span>{expiry}</span>}
          {session.expires_at && <span>{t(MSG.expiresAt, { when: fmtDateTime(session.expires_at) })}</span>}
          <span className="inline-flex items-center gap-1">
            <Workflow className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.wfCount, { count: wfCount })}
          </span>
        </div>
        {probeOutcome && (
          <div className="mt-2">
            <span
              className={cn("inline-block rounded-full px-2.5 py-0.5 text-xs font-medium", probeStatusCls(probeOutcome.status))}
              data-status={probeOutcome.status}
            >
              {t(MSG.probe, { result: probeStatusText(probeOutcome.status) })}
            </span>
          </div>
        )}
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <Button
          variant="ghost"
          className="px-2 py-1"
          aria-label={t(MSG.renameAria)}
          title={t(MSG.rename)}
          onClick={() => onRename(session)}
        >
          <Pencil className="h-4 w-4" aria-hidden="true" />
        </Button>
        <Button
          variant="ghost"
          className="px-2 py-1"
          aria-label={t(MSG.transferAria)}
          title={t(MSG.transfer)}
          onClick={() => onTransfer(session)}
        >
          <UserCog className="h-4 w-4" aria-hidden="true" />
        </Button>
        <Button
          variant="ghost"
          className="px-2 py-1"
          aria-label={t(MSG.probeAria)}
          title={t(MSG.probeTitle)}
          disabled={isProbing}
          onClick={() => onProbe(session)}
        >
          <ShieldCheck className="h-4 w-4" aria-hidden="true" />
        </Button>
        {!session.revoked && (
          <Button
            variant={expired ? "primary" : "ghost"}
            aria-label={t(MSG.relogin)}
            disabled={isRelogging}
            onClick={() => onReLogin(session)}
          >
            <RotateCw className="h-4 w-4" aria-hidden="true" />
            {isRelogging ? t(MSG.opening) : t(MSG.relogin)}
          </Button>
        )}
        {!session.revoked && (
          <Button
            variant="danger"
            className="px-2 py-1"
            aria-label={t(expired ? MSG.deleteAria : MSG.revokeAria)}
            title={t(expired ? MSG.delete : MSG.revoke)}
            onClick={() => onRevoke(session)}
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </Button>
        )}
      </div>
    </Card>
  );
}
