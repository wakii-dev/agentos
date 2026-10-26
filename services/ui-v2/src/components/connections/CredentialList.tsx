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
import { dateInDays } from "./CredentialRegisterForm";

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
      onDone(`Đã thay mã cho “${cred.label || cred.server_key}”.`);
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (secret.trim()) save.mutate(); };
  return (
    <form className="mt-3 flex flex-wrap items-end gap-3" aria-label={`Thay mã ${cred.label || cred.server_key}`} onSubmit={submit}>
      <Field label="Mã truy cập mới" id={`${idp}-secret`}>
        <TextInput id={`${idp}-secret`} type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} />
      </Field>
      <Field label="Hạn dùng mới" id={`${idp}-expiry`}>
        <TextInput id={`${idp}-expiry`} type="date" value={expiry} min={dateInDays(1)} max={dateInDays(maxDays - 1)}
          onChange={(e) => setExpiry(e.target.value)} />
      </Field>
      <Button type="submit" disabled={!secret.trim() || save.isPending}>{save.isPending ? "Đang lưu…" : "Lưu mã mới"}</Button>
      {save.isError && <div className="w-full"><ErrorNote message={connectionErrorMessage(save.error, "Không thay được mã.")} /></div>}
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
      onDone(`Đã thu hồi “${name}” và gỡ khỏi ${r.bindings_revoked} bước.`);
    },
  });
  const live = cred.status !== "revoked";
  return (
    <tr className="border-t border-line-soft align-top">
      <td className="px-4 py-3 text-ink">
        <p className="font-semibold">{name}</p>
        <p className="text-xs text-muted">{serverName}</p>
        {rotating && <RotateForm cred={cred} maxDays={maxDays} tenant={tenant} onDone={(m) => { setRotating(false); onDone(m); }} />}
        {revoke.isError && <ErrorNote message={connectionErrorMessage(revoke.error, "Không thu hồi được.")} />}
      </td>
      <td className="px-4 py-3"><Badge className={status.cls}>{status.text}</Badge></td>
      <td className="px-4 py-3 text-muted">{fmtDateTime(cred.expires_at)}</td>
      <td className="px-4 py-3">
        {live && (
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" onClick={() => setRotating((v) => !v)} aria-expanded={rotating}
              aria-label={`Thay mã ${name}`}>{rotating ? "Đóng" : "Thay mã"}</Button>
            <Button variant="danger" disabled={revoke.isPending} aria-label={confirming ? `Xác nhận thu hồi ${name}` : `Thu hồi ${name}`}
              onClick={() => (confirming ? revoke.mutate() : setConfirming(true))}>
              {confirming ? "Xác nhận thu hồi" : "Thu hồi"}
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
    <AdminTable caption="Kết nối của tôi" columns={["Kết nối", "Trạng thái", "Hết hạn", "Thao tác"]} minWidth="40rem">
      {data.items.map((cred) => (
        <CredentialRow key={cred.id} cred={cred} serverName={names.get(cred.server_key) ?? cred.server_key}
          maxDays={data.max_days} tenant={foreignTenant(data)} onDone={onDone} />
      ))}
    </AdminTable>
  );
}
