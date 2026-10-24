/**
 * Đăng ký một kết nối (mã truy cập cá nhân) cho một hệ thống `skill_owner_secret`
 * (spec mcp-enabler R-6): chọn hệ thống, đặt tên, dán mã, chọn hạn dùng, đồng ý văn bản
 * ủy quyền đang hiển thị (phiên bản gửi kèm — server từ chối phiên bản cũ).
 *
 * Mã chỉ nằm trong state của form tới khi gửi, rồi bị xoá; server không bao giờ trả lại.
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { CheckboxField, SelectInput } from "@/components/admin/adminUi";
import {
  connectionErrorMessage, credentialKeys, endOfDayIso, mcpCredentialsApi, type MyCredentials,
} from "@/lib/mcpCredentialsApi";

/** yyyy-mm-dd của hôm nay + `days` (giờ địa phương) — giá trị cho `<input type="date">`. */
export function dateInDays(days: number, from: Date = new Date()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function CredentialRegisterForm({ data, onDone }: { data: MyCredentials; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const servers = data.servers.filter((s) => s.enabled);
  const [server, setServer] = useState(servers[0]?.server_key ?? "");
  const [label, setLabel] = useState("");
  const [secret, setSecret] = useState("");
  const [expiry, setExpiry] = useState(dateInDays(90));
  const [agreed, setAgreed] = useState(false);
  const serverName = servers.find((s) => s.server_key === server)?.display_name ?? server;

  const save = useMutation({
    mutationFn: () => mcpCredentialsApi.register({
      server_key: server, secret, label: label.trim(), expires_at: endOfDayIso(expiry),
      consent_text_version: data.consent.version,
    }),
    onSuccess: (row) => {
      setSecret(""); setLabel(""); setAgreed(false);
      qc.invalidateQueries({ queryKey: credentialKeys.all });
      onDone(`Đã lưu kết nối “${row.label || serverName}”. Mã truy cập không hiển thị lại.`);
    },
  });

  if (servers.length === 0) {
    return <p className="text-sm text-muted">Chưa có hệ thống nào nhận kết nối cá nhân — quản trị cần bật cho hệ thống trước.</p>;
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (secret.trim() && agreed && server) save.mutate();
  };

  return (
    <form className="flex flex-col gap-4" aria-label="Đăng ký kết nối" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Hệ thống" id="cred-server">
          <SelectInput id="cred-server" value={server} onChange={(e) => { setServer(e.target.value); setAgreed(false); }}>
            {servers.map((s) => <option key={s.server_key} value={s.server_key}>{s.display_name}</option>)}
          </SelectInput>
        </Field>
        <Field label="Tên gợi nhớ" id="cred-label" hint="Ví dụ: Jira của tôi (tuỳ chọn).">
          <TextInput id="cred-label" value={label} maxLength={120} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <Field label="Mã truy cập cá nhân (PAT)" id="cred-secret" hint="Dán mã lấy từ hệ thống. Sau khi lưu, mã không bao giờ hiển thị lại.">
          <TextInput id="cred-secret" type="password" autoComplete="off" spellCheck={false}
            value={secret} onChange={(e) => setSecret(e.target.value)} />
        </Field>
        <Field label="Hạn dùng (ngày cuối)" id="cred-expiry" hint={`Tối đa ${data.max_days} ngày; hệ thống nhắc trước 7 ngày.`}>
          <TextInput id="cred-expiry" type="date" value={expiry} min={dateInDays(1)} max={dateInDays(data.max_days - 1)}
            onChange={(e) => setExpiry(e.target.value)} />
        </Field>
      </div>
      <CheckboxField id="cred-consent" checked={agreed} onChange={(e) => setAgreed(e.target.checked)}
        label={data.consent.text.replace("{server}", serverName)}
        hint={`Văn bản ủy quyền phiên bản ${data.consent.version}.`} />
      {save.isError && <ErrorNote message={connectionErrorMessage(save.error, "Không lưu được kết nối.")} />}
      <div>
        <Button type="submit" disabled={!secret.trim() || !agreed || !expiry || save.isPending}>
          {save.isPending ? "Đang lưu…" : "Lưu kết nối"}
        </Button>
      </div>
    </form>
  );
}
