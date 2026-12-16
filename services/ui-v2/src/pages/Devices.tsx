/**
 * "Thiết bị" — máy người dùng đã liên kết với nền tảng (spec
 * `v3-overnight-fe-device` R-2 · surface của `routes_devices.py` O-1/O-6).
 *
 * Bốn việc người dùng làm được ở đây: xem danh sách máy, liên kết máy mới, cấp
 * quyền thư mục cho một máy, thu hồi một máy.
 *
 * Lọc chạy ở SERVER (`status`/`include_revoked`/`scope` là query của
 * `GET /devices`) để không lệch với phân trang keyset: lọc ở client trên một
 * trang đã cắt sẽ cho kết quả thiếu mà người dùng không biết. Phân trang theo
 * `next_cursor` ("Xem thêm") đúng hợp đồng cursor của backend.
 *
 * `scope=tenant` (xem máy của cả đơn vị) chỉ hiện khi có `devices.manage` —
 * route trả 403 thẳng chứ KHÔNG âm thầm thu về "máy của tôi", nên mời người
 * không có quyền bấm vào đó là mời họ vào một lỗi.
 *
 * Đầu trang: thẻ "Tải RAI Cowork" (spec cowork-appcenter-distribution R-6) —
 * `components/devices/CoworkDownloadCard.tsx`. Cuối trang: khu "Tự duyệt gửi biểu
 * mẫu" (spec mcp-enablement R-13) — `components/devices/StandingApprovalsSection.tsx`.
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop, Plus } from "lucide-react";
import { Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { useCapabilitySet } from "@/lib/useCapability";
import { fmtDateTime } from "@/lib/format";
import { DevicePairDialog } from "@/pages/DevicesPairDialog";
import { DeviceGrantsDialog, DeviceRevokeDialog } from "@/pages/DevicesDialogs";
import { StandingApprovalsSection } from "@/components/devices/StandingApprovalsSection";
import { CoworkDownloadCard } from "@/components/devices/CoworkDownloadCard";
import {
  type Device, capabilityLabel, deviceErrorMessage, deviceStatusChip, devicesApi, osLabel,
} from "@/lib/devicesApi";
import { t } from "@/lib/i18n";
import { DEVICES_MSG as MSG } from "@/pages/Devices.messages";

const SELECT_CLASS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** `registry.STATUS_VALUES` + mục "mọi trạng thái" — nhãn cùng nguồn với huy hiệu trạng thái. */
const STATUS_VALUES = ["", "pending", "active", "revoked", "expired"];
const statusOptionLabel = (value: string) => (value ? deviceStatusChip(value).text : t(MSG.allStatuses));

const PAGE_LIMIT = 50;

function DeviceRow({
  device, onGrant, onRevoke,
}: { device: Device; onGrant: () => void; onRevoke: () => void }) {
  const chip = deviceStatusChip(device.status);
  const caps = device.capabilities ?? [];
  // Mỗi máy là một vùng có TÊN: người dùng trình đọc màn hình nhảy giữa các máy
  // thay vì nghe một chuỗi nút "Thu hồi" không biết của máy nào.
  const headingId = `device-${device.device_id}-name`;
  return (
    <section aria-labelledby={headingId}>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
            <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent/10 text-accent">
              <Laptop className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 id={headingId} className="truncate text-base font-semibold text-ink" data-i18n="user-content">
                  {device.display_name}
                </h2>
                {/* Máy đang dùng (active) chỉ cần chip online/offline; máy đã thu hồi chỉ cần chip trạng thái (U-7). */}
                {device.status !== "active" && <Badge className={chip.cls}>{chip.text}</Badge>}
                {/* `online` do server tính theo cửa sổ 60s — không tự suy ở FE. */}
                {device.status !== "revoked" && (
                  <Badge className={device.online ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                    {device.online ? t(MSG.online) : t(MSG.offline)}
                  </Badge>
                )}
              </div>
              <p className="mt-1 text-sm text-muted">
                {t(MSG.osOwner, { os: osLabel(device.os_info), owner: device.user_sub ?? "—" })}
              </p>
              <p className="mt-0.5 text-xs text-muted">
                {t(MSG.dates, { linked: fmtDateTime(device.created_at), lastSeen: fmtDateTime(device.last_seen_at) })}
              </p>
              {caps.length > 0 && (
                <ul className="mt-2 flex flex-wrap gap-1.5">
                  {caps.map((c) => (
                    <li key={c}>
                      <Badge className="bg-card-2 text-muted">{capabilityLabel(c)}</Badge>
                    </li>
                  ))}
                </ul>
              )}
              {device.status === "revoked" && (
                <p className="mt-2 text-xs text-status-err">
                  {t(MSG.revokedAt, { time: fmtDateTime(device.revoked_at) })}
                  {device.revoke_reason ? ` · ${device.revoke_reason}` : ""}
                </p>
              )}
            </div>
          </div>
          {device.status !== "revoked" && (
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {/* `routes_device_grants` chỉ nhận máy `active` (còn lại 409). */}
              {device.status === "active" && (
                <Button
                  variant="ghost"
                  aria-label={t(MSG.grantAria, { name: device.display_name })}
                  onClick={onGrant}
                >
                  {t(MSG.grant)}
                </Button>
              )}
              <Button
                variant="danger"
                aria-label={t(MSG.revokeAria, { name: device.display_name })}
                onClick={onRevoke}
              >
                {t(MSG.revoke)}
              </Button>
            </div>
          )}
        </div>
      </Card>
    </section>
  );
}

export function DevicesPage() {
  const queryClient = useQueryClient();
  const { can } = useCapabilitySet();
  const mayManage = can("devices.manage");

  const [status, setStatus] = useState("");
  const [includeRevoked, setIncludeRevoked] = useState(false);
  const [tenantScope, setTenantScope] = useState(false);
  // Mỗi trang keyset là một lần gọi; `cursor` = con trỏ của trang kế.
  const [cursor, setCursor] = useState<string | undefined>(undefined);
  const [loaded, setLoaded] = useState<Device[]>([]);
  const [pairing, setPairing] = useState(false);
  const [granting, setGranting] = useState<Device | null>(null);
  const [revoking, setRevoking] = useState<Device | null>(null);

  const reset = () => {
    setCursor(undefined);
    setLoaded([]);
  };

  const refresh = () => {
    reset();
    queryClient.invalidateQueries({ queryKey: ["devices"] });
  };

  const page = useQuery({
    queryKey: ["devices", { status, includeRevoked, tenantScope, cursor }],
    queryFn: () =>
      devicesApi.listDevices({
        scope: tenantScope ? "tenant" : "mine",
        status: status || undefined,
        include_revoked: includeRevoked || undefined,
        cursor,
        limit: PAGE_LIMIT,
      }),
  });

  // `loaded` giữ các trang TRƯỚC; trang hiện tại luôn lấy tươi từ query.
  const items = [...loaded, ...(page.data?.items ?? [])];
  const canLoadMore = !!page.data?.has_more && !!page.data?.next_cursor;

  return (
    <PageFrame className="ao-rise" head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={
          <Button onClick={() => setPairing(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" /> {t(MSG.pair)}
          </Button>
        }
      />

      <div className="mb-5 flex flex-wrap items-end gap-4">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="device-status" className="text-sm font-medium text-ink">{t(MSG.statusLabel)}</label>
          <select
            id="device-status"
            className={SELECT_CLASS}
            value={status}
            onChange={(e) => {
              reset();
              setStatus(e.target.value);
            }}
          >
            {STATUS_VALUES.map((v) => (
              <option key={v} value={v}>{statusOptionLabel(v)}</option>
            ))}
          </select>
        </div>

        <label className="flex items-center gap-2 pb-2 text-sm text-ink">
          <input
            type="checkbox"
            className="h-4 w-4 accent-accent"
            checked={includeRevoked}
            onChange={(e) => {
              reset();
              setIncludeRevoked(e.target.checked);
            }}
          />
          {t(MSG.includeRevoked)}
        </label>

        {mayManage && (
          <label className="flex items-center gap-2 pb-2 text-sm text-ink">
            <input
              type="checkbox"
              className="h-4 w-4 accent-accent"
              checked={tenantScope}
              onChange={(e) => {
                reset();
                setTenantScope(e.target.checked);
              }}
            />
            {t(MSG.tenantScope)}
          </label>
        )}
      </div>
      </>
    )}>
      <CoworkDownloadCard />

      {page.isLoading && items.length === 0 && <Spinner label={t(MSG.loading)} />}
      {page.isError && (
        <ErrorNote message={deviceErrorMessage(page.error, t(MSG.loadError))} />
      )}

      {!page.isLoading && !page.isError && items.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={
            status || includeRevoked
              ? t(MSG.emptyFiltered)
              : t(MSG.emptyHint)
          }
        />
      )}

      {items.length > 0 && (
        <>
          <div className="flex flex-col gap-4">
            {items.map((device) => (
              <DeviceRow
                key={device.device_id}
                device={device}
                onGrant={() => setGranting(device)}
                onRevoke={() => setRevoking(device)}
              />
            ))}
          </div>
          <div className="mt-6 flex items-center justify-center gap-3">
            {canLoadMore && (
              <Button
                variant="ghost"
                disabled={page.isFetching}
                onClick={() => {
                  setLoaded(items);
                  setCursor(page.data?.next_cursor ?? undefined);
                }}
              >
                {page.isFetching ? t(MSG.loadingMore) : t(MSG.more)}
              </Button>
            )}
            <span className="text-xs text-muted">{t(MSG.shown, { n: items.length })}</span>
          </div>
        </>
      )}

      <StandingApprovalsSection />

      {pairing && <DevicePairDialog onClose={() => setPairing(false)} onPaired={refresh} />}
      {granting && (
        <DeviceGrantsDialog device={granting} onClose={() => setGranting(null)} />
      )}
      {revoking && (
        <DeviceRevokeDialog
          device={revoking}
          onClose={() => setRevoking(null)}
          onRevoked={refresh}
        />
      )}
    </PageFrame>
  );
}
