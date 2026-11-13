/**
 * Danh sách kết nối của tôi + "Thay mã" (cùng mã kết nối ⇒ các bước đã gắn vẫn chạy) +
 * "Thu hồi" (gỡ luôn mọi bước đang dùng — bấm hai lần để xác nhận). Chỉ metadata.
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { AdminTable } from "@/components/admin/adminUi";
import { fmtDateTime } from "@/lib/format";
import {
  CREDENTIAL_STATUS_LABEL, connectionErrorMessage, credentialKeys, endOfDayIso, foreignTenant,
  mcpCredentialsApi, type McpCredential, type MyCredentials,
} from "@/lib/mcpCredentialsApi";
import { defineMessages, t } from "@/lib/i18n";
import { dateInDays } from "./CredentialRegisterForm";

const MSG = defineMessages({
  rotated: { id: "work.connections.list.rotated", defaultMessage: "Đã thay mã cho “{name}”.", description: "Sau khi thay mã truy cập; {name} tên kết nối" },
  rotateAria: { id: "work.connections.list.rotate-aria", defaultMessage: "Thay mã {name}", description: "aria-label form/nút thay mã; {name} tên kết nối" },
  newSecret: { id: "work.connections.list.new-secret", defaultMessage: "Mã truy cập mới", description: "Nhãn ô mã truy cập mới" },
  newExpiry: { id: "work.connections.list.new-expiry", defaultMessage: "Hạn dùng mới", description: "Nhãn ô hạn dùng mới" },
  saving: { id: "work.connections.list.saving", defaultMessage: "Đang lưu…", description: "Nút lưu mã khi đang lưu" },
  saveSecret: { id: "work.connections.list.save-secret", defaultMessage: "Lưu mã mới", description: "Nút lưu mã truy cập mới" },
  groupTenants: { id: "work.connections.list.group-tenants", defaultMessage: "Dùng ở các đơn vị: {units}", description: "Các đơn vị cùng một lần đăng ký mã (đổi mã / thu hồi áp cho tất cả); {units} danh sách mã đơn vị" },
  rotateError: { id: "work.connections.list.rotate-error", defaultMessage: "Không thay được mã.", description: "Lỗi khi thay mã" },
  revoked: { id: "work.connections.list.revoked", defaultMessage: "Đã thu hồi “{name}” và gỡ khỏi {count, plural, other {{count} bước}}.", description: "Sau khi thu hồi kết nối; {name} tên kết nối, {count} số bước bị gỡ" },
  revokeError: { id: "work.connections.list.revoke-error", defaultMessage: "Không thu hồi được.", description: "Lỗi khi thu hồi kết nối" },
  close: { id: "work.connections.list.close", defaultMessage: "Đóng", description: "Nút đóng form thay mã" },
  rotate: { id: "work.connections.list.rotate", defaultMessage: "Thay mã", description: "Nút mở form thay mã" },
  confirmRevokeAria: { id: "work.connections.list.confirm-revoke-aria", defaultMessage: "Xác nhận thu hồi {name}", description: "aria-label nút xác nhận thu hồi; {name} tên kết nối" },
  revokeAria: { id: "work.connections.list.revoke-aria", defaultMessage: "Thu hồi {name}", description: "aria-label nút thu hồi; {name} tên kết nối" },
  confirmRevoke: { id: "work.connections.list.confirm-revoke", defaultMessage: "Xác nhận thu hồi", description: "Nút xác nhận thu hồi (bấm lần hai)" },
  revoke: { id: "work.connections.list.revoke", defaultMessage: "Thu hồi", description: "Nút thu hồi kết nối" },
  caption: { id: "work.connections.list.caption", defaultMessage: "Kết nối của tôi", description: "Chú thích bảng kết nối của tôi" },
  colConnection: { id: "work.connections.list.col-connection", defaultMessage: "Kết nối", description: "Cột tên kết nối" },
  colStatus: { id: "work.connections.list.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colExpires: { id: "work.connections.list.col-expires", defaultMessage: "Hết hạn", description: "Cột ngày hết hạn" },
  colActions: { id: "work.connections.list.col-actions", defaultMessage: "Thao tác", description: "Cột thao tác" },
});

function RotateForm({ cred, maxDays, tenant, onDone }: {
  cred: McpCredential; maxDays: number; tenant?: string; onDone: (m: string) => void;
}) {
  const qc = useQueryClient();
  const [secret, setSecret] = useState("");
  const [expiry, setExpiry] = useState(dateInDays(90));
  const idp = `rotate-${cred.id}`;
  const save = useMutation({
    mutationFn: () => mcpCredentialsApi.rotate(cred.id, { secret, expires_at: endOfDayIso(expiry) }, tenant),
    onSuccess: () => {
      setSecret("");
      qc.invalidateQueries({ queryKey: credentialKeys.all });
      onDone(t(MSG.rotated, { name: cred.label || cred.server_key }));
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (secret.trim()) save.mutate(); };
  return (
    <form className="mt-3 flex flex-wrap items-end gap-3" aria-label={t(MSG.rotateAria, { name: cred.label || cred.server_key })} onSubmit={submit}>
      <Field label={t(MSG.newSecret)} id={`${idp}-secret`}>
        <TextInput id={`${idp}-secret`} type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} />
      </Field>
      <Field label={t(MSG.newExpiry)} id={`${idp}-expiry`}>
        <TextInput id={`${idp}-expiry`} type="date" value={expiry} min={dateInDays(1)} max={dateInDays(maxDays - 1)}
          onChange={(e) => setExpiry(e.target.value)} />
      </Field>
      <Button type="submit" disabled={!secret.trim() || save.isPending}>{save.isPending ? t(MSG.saving) : t(MSG.saveSecret)}</Button>
      {save.isError && <div className="w-full"><ErrorNote message={connectionErrorMessage(save.error, t(MSG.rotateError))} /></div>}
    </form>
  );
}

function CredentialRow({ cred, serverName, maxDays, tenant, onDone }: {
  cred: McpCredential; serverName: string; maxDays: number; tenant?: string; onDone: (m: string) => void;
}) {
  const qc = useQueryClient();
  const [rotating, setRotating] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const status = CREDENTIAL_STATUS_LABEL[cred.status];
  const name = cred.label || serverName;
  const revoke = useMutation({
    mutationFn: () => mcpCredentialsApi.revoke(cred.id, tenant),
    onSuccess: (r) => {
      setConfirming(false);
      qc.invalidateQueries({ queryKey: credentialKeys.all });
      onDone(t(MSG.revoked, { name, count: r.bindings_revoked }));
    },
  });
  const live = cred.status !== "revoked";
  return (
    <tr className="border-t border-line-soft align-top">
      <td className="px-4 py-3 text-ink">
        <p className="font-semibold" data-i18n="user-content">{name}</p>
        <p className="text-xs text-muted">{serverName}</p>
        {(cred.group_tenants?.length ?? 0) > 1 && (
          <p className="text-xs text-muted">{t(MSG.groupTenants, { units: cred.group_tenants!.join(", ") })}</p>
        )}
        {rotating && <RotateForm cred={cred} maxDays={maxDays} tenant={tenant} onDone={(m) => { setRotating(false); onDone(m); }} />}
        {revoke.isError && <ErrorNote message={connectionErrorMessage(revoke.error, t(MSG.revokeError))} />}
      </td>
      <td className="px-4 py-3"><Badge className={status.cls}>{status.text}</Badge></td>
      <td className="px-4 py-3 text-muted">{fmtDateTime(cred.expires_at)}</td>
      <td className="px-4 py-3">
        {live && (
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" onClick={() => setRotating((v) => !v)} aria-expanded={rotating}
              aria-label={t(MSG.rotateAria, { name })}>{t(rotating ? MSG.close : MSG.rotate)}</Button>
            <Button variant="danger" disabled={revoke.isPending} aria-label={t(confirming ? MSG.confirmRevokeAria : MSG.revokeAria, { name })}
              onClick={() => (confirming ? revoke.mutate() : setConfirming(true))}>
              {t(confirming ? MSG.confirmRevoke : MSG.revoke)}
            </Button>
          </div>
        )}
      </td>
    </tr>
  );
}

export function CredentialList({ data, onDone }: { data: MyCredentials; onDone: (m: string) => void }) {
  const names = new Map(data.servers.map((s) => [s.server_key, s.display_name]));
  return (
    <AdminTable caption={t(MSG.caption)} columns={[t(MSG.colConnection), t(MSG.colStatus), t(MSG.colExpires), t(MSG.colActions)]} minWidth="40rem">
      {data.items.map((cred) => (
        <CredentialRow key={cred.id} cred={cred} serverName={names.get(cred.server_key) ?? cred.server_key}
          maxDays={data.max_days} tenant={foreignTenant(data)} onDone={onDone} />
      ))}
    </AdminTable>
  );
}
