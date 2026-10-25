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
      onDone(`Đã ngắt “${name}” và gỡ khỏi ${r.bindings_revoked} bước.`);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: vendorKeys.all }),
  });
  return (
    <tr className="border-t border-line-soft align-top">
      <td className="px-4 py-3 text-ink">
        <p className="font-semibold">{name}</p>
        <p className="text-xs text-muted">{vendorName} · {conn.account_kind} · {conn.account_ref}</p>
        {drop.isError && <ErrorNote message={connectionErrorMessage(drop.error, "Không ngắt được kết nối.")} />}
      </td>
      <td className="px-4 py-3"><Badge className={status.cls}>{status.text}</Badge></td>
      <td className="px-4 py-3 text-muted">
        {fmtDateTime(conn.expires_at)}
        {conn.refreshable && <p className="text-xs">Tự làm mới</p>}
      </td>
      <td className="px-4 py-3">
        {conn.status !== "revoked" && (
          <Button variant="danger" disabled={drop.isPending}
            aria-label={confirming ? `Xác nhận ngắt ${name}` : `Ngắt kết nối ${name}`}
            onClick={() => (confirming ? drop.mutate() : setConfirming(true))}>
            {confirming ? "Xác nhận ngắt" : "Ngắt kết nối"}
          </Button>
        )}
      </td>
    </tr>
  );
}

export function VendorConnectionTable({ data, onDone }: { data: VendorConnectionList; onDone: (m: string) => void }) {
  const names = new Map(data.vendors.map((v) => [v.server_key, v.display_name]));
  return (
    <AdminTable caption="Kết nối hãng ngoài của tôi" columns={["Tài khoản", "Trạng thái", "Hết hạn", "Thao tác"]} minWidth="40rem">
      {data.items.map((c) => (
        <Row key={c.id} conn={c} vendorName={names.get(c.server_key) ?? c.server_key}
          tenant={foreignTenant(data)} onDone={onDone} />
      ))}
    </AdminTable>
  );
}
