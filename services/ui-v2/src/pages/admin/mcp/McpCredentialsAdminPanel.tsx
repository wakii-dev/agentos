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
import {
  CREDENTIAL_STATUS_LABEL, connectionErrorMessage, credentialKeys, mcpCredentialsApi, type McpCredential,
} from "@/lib/mcpCredentialsApi";
import { ReasonField, reasonOk } from "./mcpShared";

function RevokeCell({ tenantId, cred, onDone }: { tenantId: string; cred: McpCredential; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const revoke = useMutation({
    mutationFn: () => mcpCredentialsApi.adminRevoke(tenantId, cred.id, reason.trim()),
    onSuccess: (r) => {
      setOpen(false);
      qc.invalidateQueries({ queryKey: credentialKeys.all });
      onDone(`Đã thu hồi kết nối của ${cred.owner_sub} (${r.bindings_revoked} bước bị gỡ).`);
    },
  });
  if (cred.status === "revoked") return null;
  if (!open) {
    return <Button variant="danger" onClick={() => setOpen(true)} aria-label={`Thu hồi kết nối ${cred.id}`}>Thu hồi</Button>;
  }
  return (
    <div className="flex flex-col gap-2">
      <ReasonField id={`admin-revoke-${cred.id}`} value={reason} onChange={setReason} />
      <div className="flex gap-2">
        <Button variant="danger" disabled={!reasonOk(reason) || revoke.isPending} onClick={() => revoke.mutate()}>
          Xác nhận thu hồi
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>Huỷ</Button>
      </div>
      {revoke.isError && <ErrorNote message={connectionErrorMessage(revoke.error, "Không thu hồi được.")} />}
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
      <h2 id="mcp-cred-admin-heading" className="text-base font-semibold text-ink">Kết nối cá nhân của người dùng</h2>
      <Field label="Chuỗi (tenant) của kết nối" id="mcp-cred-admin-tenant">
        <SelectInput id="mcp-cred-admin-tenant" value={tenantId} onChange={(e) => { setTenantId(e.target.value); setSaved(""); }}>
          {(tenantRows ?? []).map((t) => (
            <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
          ))}
        </SelectInput>
      </Field>
      <SavedNote message={saved} />
      {tenantsQ.isError && <ErrorNote message={adminErrorMessage(tenantsQ.error, "Không tải được danh sách chuỗi.")} />}
      {listQ.isLoading && <Spinner label="Đang tải kết nối…" />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, "Không tải được kết nối của chuỗi.")} />}
      {listQ.isSuccess && items.length === 0 && <EmptyState title="Chuỗi này chưa có kết nối cá nhân nào" />}
      {items.length > 0 && (
        <AdminTable caption="Kết nối cá nhân của chuỗi" columns={["Chủ sở hữu", "Hệ thống", "Trạng thái", "Hết hạn", "Thao tác"]}>
          {items.map((c) => {
            const status = CREDENTIAL_STATUS_LABEL[c.status];
            return (
              <tr key={c.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3 text-ink">{c.owner_sub}<p className="text-xs text-muted">{c.label}</p></td>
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
