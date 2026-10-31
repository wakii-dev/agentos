/**
 * Quản trị kết nối cá nhân của một chuỗi (spec mcp-enabler R-11): xem metadata (ai, hệ
 * thống, trạng thái, hạn) và thu hồi kèm lý do (ghi kiểm toán `admin.mcp.credential_revoke`).
 * Không bao giờ có giá trị mã. Quyền `mcp.credential.admin`.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, EmptyState, ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import {
  CREDENTIAL_STATUS_LABEL, connectionErrorMessage, credentialKeys, mcpCredentialsApi, type McpCredential,
} from "@/lib/mcpCredentialsApi";
import { ReasonField, reasonOk } from "./mcpShared";

const MSG = defineMessages({
  revoked: { id: "admin.mcp.credentials.revoked", defaultMessage: "Đã thu hồi kết nối của {owner} ({steps} bước bị gỡ).", description: "Thông báo sau khi thu hồi kết nối cá nhân; {owner} = người sở hữu, {steps} = số bước bị gỡ" },
  revokeAria: { id: "admin.mcp.credentials.revoke-aria", defaultMessage: "Thu hồi kết nối {id}", description: "aria-label nút thu hồi một kết nối; {id} = mã kết nối" },
  revoke: { id: "admin.mcp.credentials.revoke", defaultMessage: "Thu hồi", description: "Nút mở form thu hồi kết nối" },
  confirm: { id: "admin.mcp.credentials.confirm-revoke", defaultMessage: "Xác nhận thu hồi", description: "Nút xác nhận thu hồi kết nối" },
  cancel: { id: "admin.mcp.credentials.cancel", defaultMessage: "Huỷ", description: "Nút huỷ thu hồi" },
  revokeError: { id: "admin.mcp.credentials.revoke-error", defaultMessage: "Không thu hồi được.", description: "Lỗi chung khi thu hồi kết nối thất bại" },
  heading: { id: "admin.mcp.credentials.heading", defaultMessage: "Kết nối cá nhân của người dùng", description: "Tiêu đề khối quản trị kết nối cá nhân" },
  tenant: { id: "admin.mcp.credentials.tenant", defaultMessage: "Chuỗi (tenant) của kết nối", description: "Nhãn ô chọn pháp nhân (chuỗi) để xem kết nối" },
  tenantsError: { id: "admin.mcp.credentials.tenants-error", defaultMessage: "Không tải được danh sách chuỗi.", description: "Lỗi tải danh sách pháp nhân (chuỗi)" },
  loading: { id: "admin.mcp.credentials.loading", defaultMessage: "Đang tải kết nối…", description: "Spinner khi tải kết nối cá nhân" },
  listError: { id: "admin.mcp.credentials.list-error", defaultMessage: "Không tải được kết nối của chuỗi.", description: "Lỗi tải kết nối cá nhân của pháp nhân" },
  empty: { id: "admin.mcp.credentials.empty", defaultMessage: "Chuỗi này chưa có kết nối cá nhân nào", description: "Trạng thái rỗng: pháp nhân chưa có kết nối cá nhân" },
  caption: { id: "admin.mcp.credentials.caption", defaultMessage: "Kết nối cá nhân của chuỗi", description: "Caption bảng kết nối cá nhân" },
  colOwner: { id: "admin.mcp.credentials.col-owner", defaultMessage: "Chủ sở hữu", description: "Cột bảng: chủ sở hữu kết nối" },
  colSystem: { id: "admin.mcp.credentials.col-system", defaultMessage: "Hệ thống", description: "Cột bảng: hệ thống (máy chủ MCP)" },
  colStatus: { id: "admin.mcp.credentials.col-status", defaultMessage: "Trạng thái", description: "Cột bảng: trạng thái kết nối" },
  colExpires: { id: "admin.mcp.credentials.col-expires", defaultMessage: "Hết hạn", description: "Cột bảng: thời điểm hết hạn" },
  colActions: { id: "admin.mcp.credentials.col-actions", defaultMessage: "Thao tác", description: "Cột bảng: thao tác" },
});

function RevokeCell({ tenantId, cred, onDone }: { tenantId: string; cred: McpCredential; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const revoke = useMutation({
    mutationFn: () => mcpCredentialsApi.adminRevoke(tenantId, cred.id, reason.trim()),
    onSuccess: (r) => {
      setOpen(false);
      qc.invalidateQueries({ queryKey: credentialKeys.all });
      onDone(t(MSG.revoked, { owner: cred.owner_sub, steps: r.bindings_revoked }));
    },
  });
  if (cred.status === "revoked") return null;
  if (!open) {
    return <Button variant="danger" onClick={() => setOpen(true)} aria-label={t(MSG.revokeAria, { id: cred.id })}>{t(MSG.revoke)}</Button>;
  }
  return (
    <div className="flex flex-col gap-2">
      <ReasonField id={`admin-revoke-${cred.id}`} value={reason} onChange={setReason} />
      <div className="flex gap-2">
        <Button variant="danger" disabled={!reasonOk(reason) || revoke.isPending} onClick={() => revoke.mutate()}>
          {t(MSG.confirm)}
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>{t(MSG.cancel)}</Button>
      </div>
      {revoke.isError && <ErrorNote message={connectionErrorMessage(revoke.error, t(MSG.revokeError))} />}
    </div>
  );
}

export function McpCredentialsAdminPanel() {
  const [tenantId, setTenantId] = useState("");
  const [saved, setSaved] = useState("");
  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);
  const listQ = useQuery({
    queryKey: credentialKeys.admin(tenantId),
    queryFn: () => mcpCredentialsApi.adminList(tenantId),
    enabled: Boolean(tenantId),
  });
  const items = listQ.data?.items ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="mcp-cred-admin-heading">
      <h2 id="mcp-cred-admin-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
      <Field label={t(MSG.tenant)} id="mcp-cred-admin-tenant">
        <SelectInput id="mcp-cred-admin-tenant" value={tenantId} onChange={(e) => { setTenantId(e.target.value); setSaved(""); }}>
          {(tenantRows ?? []).map((row) => (
            <option key={row.slug} value={row.slug}>{row.sub_label || row.display_name || row.slug}</option>
          ))}
        </SelectInput>
      </Field>
      <SavedNote message={saved} />
      {tenantsQ.isError && <ErrorNote message={adminErrorMessage(tenantsQ.error, t(MSG.tenantsError))} />}
      {listQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, t(MSG.listError))} />}
      {listQ.isSuccess && items.length === 0 && <EmptyState title={t(MSG.empty)} />}
      {items.length > 0 && (
        <AdminTable caption={t(MSG.caption)} columns={[t(MSG.colOwner), t(MSG.colSystem), t(MSG.colStatus), t(MSG.colExpires), t(MSG.colActions)]}>
          {items.map((c) => {
            const status = CREDENTIAL_STATUS_LABEL[c.status];
            return (
              <tr key={c.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3 text-ink" data-i18n="user-content">{c.owner_sub}<p className="text-xs text-muted">{c.label}</p></td>
                <td className="px-4 py-3 text-muted">{c.server_key}</td>
                <td className="px-4 py-3"><Badge className={status.cls}>{status.text}</Badge></td>
                <td className="px-4 py-3 text-muted">{fmtDateTime(c.expires_at)}</td>
                <td className="px-4 py-3"><RevokeCell tenantId={tenantId} cred={c} onDone={setSaved} /></td>
              </tr>
            );
          })}
        </AdminTable>
      )}
    </section>
  );
}
