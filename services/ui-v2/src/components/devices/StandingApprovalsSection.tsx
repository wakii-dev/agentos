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
            <h3 className="font-semibold text-ink">{title}</h3>
            <Badge className={chip.cls}>{chip.text}</Badge>
          </div>
          <p className="mt-1 text-sm text-muted">
            Máy <span className="font-medium text-ink">{item.device_name || item.device_id}</span>
            {showOwner && <> · người dùng {item.user_sub}</>}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            Tạo {fmtDateTime(item.created_at)} · dùng lần cuối {fmtDateTime(item.last_used_at)}
          </p>
          {item.status !== "active" && item.end_reason && (
            <p className="mt-0.5 text-xs text-muted">Lý do: {item.end_reason}</p>
          )}
        </div>
        {item.status === "active" && (
          <Button variant="danger" aria-label={`Thu hồi tự duyệt: ${title}`} onClick={onRevoke}>
            Thu hồi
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
      <h2 id="standing-heading" className="mb-1 text-base font-semibold text-ink">Tự duyệt gửi biểu mẫu</h2>
      <p className="mb-4 text-sm text-muted">
        Những bước gửi biểu mẫu bạn đã chọn “Tự duyệt các lần sau”: máy tự gửi mà không dừng hỏi (tóm tắt
        vẫn được lưu). Sửa quy trình hoặc biểu mẫu thì tự duyệt mất hiệu lực và hệ thống hỏi lại.
      </p>

      {mayManage && (
        <label className="mb-4 flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            className="h-4 w-4 accent-accent"
            checked={tenantScope}
            onChange={(e) => setTenantScope(e.target.checked)}
          />
          Toàn đơn vị
        </label>
      )}

      {list.data && !list.data.standing_enabled && (
        <p className="mb-4 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="note">
          Quản trị viên đã tắt tự duyệt cho đơn vị: mọi lần gửi biểu mẫu trên máy đều phải xác nhận lại, các tự
          duyệt dưới đây đang không được áp dụng.
        </p>
      )}

      {list.isLoading && <Spinner label="Đang tải tự duyệt…" />}
      {list.isError && <ErrorNote message={deviceErrorMessage(list.error, "Không tải được danh sách tự duyệt.")} />}
      {!list.isLoading && !list.isError && items.length === 0 && (
        <EmptyState
          title="Chưa có tự duyệt nào."
          hint="Khi xác nhận gửi biểu mẫu ở trang Phiếu duyệt, chọn “Tự duyệt các lần sau cho quy trình này” để tạo."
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
