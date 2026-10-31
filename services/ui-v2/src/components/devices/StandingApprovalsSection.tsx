/**
 * Khu "Tự duyệt gửi biểu mẫu" trên trang Thiết bị (spec mcp-enablement R-13 · IA:
 * không thêm mục nav; `/devices` cần `devices.link`).
 *
 * Mỗi dòng là một duyệt thường trực cho (quy trình, bước, người, máy): bước gửi
 * biểu mẫu đó trên máy đó tự gửi mà không hỏi (tóm tắt vẫn được lưu). Người dùng
 * thu hồi ở đây; `devices.manage` (IT) xem và thu hồi được của cả đơn vị.
 *
 * `standing_enabled=false` (admin tắt cờ `devices.standing_approval_enabled`) ⇒
 * các dòng còn đó nhưng KHÔNG được áp — nói rõ điều này thay vì để người dùng
 * tưởng máy vẫn tự gửi.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { useCapabilitySet } from "@/lib/useCapability";
import { fmtDateTime } from "@/lib/format";
import { deviceErrorMessage } from "@/lib/devicesApi";
import { type DeviceStandingApproval, deviceWriteApi, standingStatusChip } from "@/lib/deviceWriteApi";
import { StandingRevokeDialog, standingTitle } from "@/components/devices/StandingRevokeDialog";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  device: { id: "work.devices.standing.device", defaultMessage: "Máy <b>{name}</b>", description: "Dòng tên máy của một tự duyệt; <b> bọc tên máy {name}" },
  owner: { id: "work.devices.standing.owner", defaultMessage: " · người dùng {user}", description: "Hậu tố chủ sở hữu tự duyệt (giữ dấu cách + chấm giữa); {user} = định danh người dùng" },
  dates: { id: "work.devices.standing.dates", defaultMessage: "Tạo {created} · dùng lần cuối {lastUsed}", description: "Ngày tạo và ngày dùng lần cuối; giá trị đã định dạng" },
  reason: { id: "work.devices.standing.reason", defaultMessage: "Lý do: {reason}", description: "Lý do kết thúc tự duyệt; {reason} do người dùng nhập" },
  revokeAria: { id: "work.devices.standing.revoke-aria", defaultMessage: "Thu hồi tự duyệt: {title}", description: "aria-label nút thu hồi; {title} = quy trình · bước" },
  revoke: { id: "work.devices.standing.revoke", defaultMessage: "Thu hồi", description: "Nút thu hồi một tự duyệt" },
  heading: { id: "work.devices.standing.heading", defaultMessage: "Tự duyệt gửi biểu mẫu", description: "Tiêu đề khu tự duyệt gửi biểu mẫu trên trang Thiết bị" },
  intro: { id: "work.devices.standing.intro", defaultMessage: "Những bước gửi biểu mẫu bạn đã chọn “Tự duyệt các lần sau”: máy tự gửi mà không dừng hỏi (tóm tắt vẫn được lưu). Sửa quy trình hoặc biểu mẫu thì tự duyệt mất hiệu lực và hệ thống hỏi lại.", description: "Giải thích khu tự duyệt; “Tự duyệt các lần sau” là tên tuỳ chọn ở trang Phiếu duyệt" },
  tenantScope: { id: "work.devices.standing.tenant-scope", defaultMessage: "Cả pháp nhân", description: "Ô chọn xem tự duyệt của cả pháp nhân (quyền devices.manage)" },
  disabled: { id: "work.devices.standing.disabled", defaultMessage: "Quản trị viên đã tắt tự duyệt cho pháp nhân: mọi lần gửi biểu mẫu trên máy đều phải xác nhận lại, các tự duyệt dưới đây đang không được áp dụng.", description: "Cảnh báo khi admin tắt cờ tự duyệt" },
  loading: { id: "work.devices.standing.loading", defaultMessage: "Đang tải tự duyệt…", description: "Spinner khi tải danh sách tự duyệt" },
  loadError: { id: "work.devices.standing.load-error", defaultMessage: "Không tải được danh sách tự duyệt.", description: "Lỗi tải danh sách tự duyệt" },
  emptyTitle: { id: "work.devices.standing.empty-title", defaultMessage: "Chưa có tự duyệt nào.", description: "Trạng thái trống của danh sách tự duyệt" },
  emptyHint: { id: "work.devices.standing.empty-hint", defaultMessage: "Khi xác nhận gửi biểu mẫu ở trang Phiếu duyệt, chọn “Tự duyệt các lần sau cho quy trình này” để tạo.", description: "Gợi ý cách tạo tự duyệt" },
});

function StandingRow({
  item, showOwner, onRevoke,
}: { item: DeviceStandingApproval; showOwner: boolean; onRevoke: () => void }) {
  const chip = standingStatusChip(item.status);
  const title = standingTitle(item);
  return (
    <li>
      <Card className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold text-ink" data-i18n="user-content">{title}</h3>
            <Badge className={chip.cls}>{chip.text}</Badge>
          </div>
          <p className="mt-1 text-sm text-muted">
            {tNode(MSG.device, {
              name: item.device_name || item.device_id,
              b: (chunks) => <span className="font-medium text-ink" data-i18n="user-content">{chunks}</span>,
            })}
            {showOwner && t(MSG.owner, { user: item.user_sub })}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            {t(MSG.dates, { created: fmtDateTime(item.created_at), lastUsed: fmtDateTime(item.last_used_at) })}
          </p>
          {item.status !== "active" && item.end_reason && (
            <p className="mt-0.5 text-xs text-muted" data-i18n="user-content">{t(MSG.reason, { reason: item.end_reason })}</p>
          )}
        </div>
        {item.status === "active" && (
          <Button variant="danger" aria-label={t(MSG.revokeAria, { title })} onClick={onRevoke}>
            {t(MSG.revoke)}
          </Button>
        )}
      </Card>
    </li>
  );
}

export function StandingApprovalsSection() {
  const queryClient = useQueryClient();
  const { can } = useCapabilitySet();
  const mayManage = can("devices.manage");
  const [tenantScope, setTenantScope] = useState(false);
  const [revoking, setRevoking] = useState<DeviceStandingApproval | null>(null);
  const scope = mayManage && tenantScope ? "tenant" : "mine";

  const list = useQuery({
    queryKey: ["device-standing-approvals", scope],
    queryFn: () => deviceWriteApi.listStanding({ status: "active", scope }),
  });
  const items = list.data?.items ?? [];

  return (
    <section aria-labelledby="standing-heading" className="mt-10">
      <h2 id="standing-heading" className="mb-1 text-base font-semibold text-ink">{t(MSG.heading)}</h2>
      <p className="mb-4 text-sm text-muted">
        {t(MSG.intro)}
      </p>

      {mayManage && (
        <label className="mb-4 flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            className="h-4 w-4 accent-accent"
            checked={tenantScope}
            onChange={(e) => setTenantScope(e.target.checked)}
          />
          {t(MSG.tenantScope)}
        </label>
      )}

      {list.data && !list.data.standing_enabled && (
        <p className="mb-4 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="note">
          {t(MSG.disabled)}
        </p>
      )}

      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && <ErrorNote message={deviceErrorMessage(list.error, t(MSG.loadError))} />}
      {!list.isLoading && !list.isError && items.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)}
        />
      )}
      {items.length > 0 && (
        <ul className="flex flex-col gap-3">
          {items.map((s) => (
            <StandingRow
              key={s.standing_id}
              item={s}
              showOwner={scope === "tenant"}
              onRevoke={() => setRevoking(s)}
            />
          ))}
        </ul>
      )}

      {revoking && (
        <StandingRevokeDialog
          standing={revoking}
          onClose={() => setRevoking(null)}
          onRevoked={() => queryClient.invalidateQueries({ queryKey: ["device-standing-approvals"] })}
        />
      )}
    </section>
  );
}
