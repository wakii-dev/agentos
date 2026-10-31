/**
 * Danh sách kết nối hãng ngoài của tôi (spec mcp-external-gateway T-8): tài khoản nào của
 * hãng nào, trạng thái, hạn token (nền tảng tự làm mới khi hãng cho phép) và "Ngắt kết
 * nối" (thu hồi ở hãng nếu hãng hỗ trợ + gỡ khỏi mọi bước — bấm hai lần để xác nhận).
 * "Kết nối lại" = bấm "Kết nối" cùng hãng: cùng tài khoản thì cập nhật đúng kết nối cũ,
 * các bước đã gắn vẫn chạy. Chỉ metadata — không có token.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { AdminTable } from "@/components/admin/adminUi";
import { fmtDateTime } from "@/lib/format";
import { CREDENTIAL_STATUS_LABEL, connectionErrorMessage, foreignTenant } from "@/lib/mcpCredentialsApi";
import {
  vendorKeys, vendorOAuthApi, type VendorConnection, type VendorConnectionList,
} from "@/lib/vendorOAuthApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  dropped: { id: "work.connections.vendor-table.dropped", defaultMessage: "Đã ngắt “{name}” và gỡ khỏi {count, plural, other {{count} bước}}.", description: "Sau khi ngắt kết nối hãng; {name} tên kết nối, {count} số bước bị gỡ" },
  dropError: { id: "work.connections.vendor-table.drop-error", defaultMessage: "Không ngắt được kết nối.", description: "Lỗi khi ngắt kết nối hãng" },
  refreshable: { id: "work.connections.vendor-table.refreshable", defaultMessage: "Tự làm mới", description: "Ghi chú: token tự làm mới" },
  confirmAria: { id: "work.connections.vendor-table.confirm-aria", defaultMessage: "Xác nhận ngắt {name}", description: "aria-label nút xác nhận ngắt; {name} tên kết nối" },
  dropAria: { id: "work.connections.vendor-table.drop-aria", defaultMessage: "Ngắt kết nối {name}", description: "aria-label nút ngắt kết nối; {name} tên kết nối" },
  confirm: { id: "work.connections.vendor-table.confirm", defaultMessage: "Xác nhận ngắt", description: "Nút xác nhận ngắt (bấm lần hai)" },
  drop: { id: "work.connections.vendor-table.drop", defaultMessage: "Ngắt kết nối", description: "Nút ngắt kết nối hãng" },
  caption: { id: "work.connections.vendor-table.caption", defaultMessage: "Kết nối hãng ngoài của tôi", description: "Chú thích bảng kết nối hãng ngoài" },
  colAccount: { id: "work.connections.vendor-table.col-account", defaultMessage: "Tài khoản", description: "Cột tài khoản" },
  colStatus: { id: "work.connections.vendor-table.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colExpires: { id: "work.connections.vendor-table.col-expires", defaultMessage: "Hết hạn", description: "Cột hết hạn" },
  colActions: { id: "work.connections.vendor-table.col-actions", defaultMessage: "Thao tác", description: "Cột thao tác" },
});

function Row({ conn, vendorName, tenant, onDone }: {
  conn: VendorConnection; vendorName: string; tenant?: string; onDone: (m: string) => void;
}) {
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const name = conn.label || conn.account_ref;
  const status = CREDENTIAL_STATUS_LABEL[conn.status];
  const drop = useMutation({
    mutationFn: () => vendorOAuthApi.disconnect(conn.id, tenant),
    onSuccess: (r) => {
      setConfirming(false);
      onDone(t(MSG.dropped, { name, count: r.bindings_revoked }));
    },
    onSettled: () => qc.invalidateQueries({ queryKey: vendorKeys.all }),
  });
  return (
    <tr className="border-t border-line-soft align-top">
      <td className="px-4 py-3 text-ink">
        <p className="font-semibold" data-i18n="user-content">{name}</p>
        <p className="text-xs text-muted" data-i18n="user-content">{vendorName} · {conn.account_kind} · {conn.account_ref}</p>
        {drop.isError && <ErrorNote message={connectionErrorMessage(drop.error, t(MSG.dropError))} />}
      </td>
      <td className="px-4 py-3"><Badge className={status.cls}>{status.text}</Badge></td>
      <td className="px-4 py-3 text-muted">
        {fmtDateTime(conn.expires_at)}
        {conn.refreshable && <p className="text-xs">{t(MSG.refreshable)}</p>}
      </td>
      <td className="px-4 py-3">
        {conn.status !== "revoked" && (
          <Button variant="danger" disabled={drop.isPending}
            aria-label={t(confirming ? MSG.confirmAria : MSG.dropAria, { name })}
            onClick={() => (confirming ? drop.mutate() : setConfirming(true))}>
            {t(confirming ? MSG.confirm : MSG.drop)}
          </Button>
        )}
      </td>
    </tr>
  );
}

export function VendorConnectionTable({ data, onDone }: { data: VendorConnectionList; onDone: (m: string) => void }) {
  const names = new Map(data.vendors.map((v) => [v.server_key, v.display_name]));
  return (
    <AdminTable caption={t(MSG.caption)} columns={[t(MSG.colAccount), t(MSG.colStatus), t(MSG.colExpires), t(MSG.colActions)]} minWidth="40rem">
      {data.items.map((c) => (
        <Row key={c.id} conn={c} vendorName={names.get(c.server_key) ?? c.server_key}
          tenant={foreignTenant(data)} onDone={onDone} />
      ))}
    </AdminTable>
  );
}
