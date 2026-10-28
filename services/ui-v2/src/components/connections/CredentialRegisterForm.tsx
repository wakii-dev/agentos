/**
 * Đăng ký một kết nối (mã truy cập cá nhân) cho một hệ thống `skill_owner_secret`
 * (spec mcp-enabler R-6): chọn hệ thống, đặt tên, dán mã, chọn hạn dùng, đồng ý văn bản
 * ủy quyền đang hiển thị (phiên bản gửi kèm — server từ chối phiên bản cũ).
 *
 * Nhân viên số dùng chung HO (X1): form đăng ký vào đơn vị đang xem; ô "Đăng ký cùng mã cho …"
 * gửi thêm một bản (cùng mã) vào từng đơn vị khác bạn quản — dùng khi các đơn vị cùng một
 * hệ thống. Mỗi đơn vị vẫn giữ kết nối riêng (kết nối và bản ghi gắn thuộc đúng một đơn vị).
 *
 * Mã chỉ nằm trong state của form tới khi gửi, rồi bị xoá; server không bao giờ trả lại.
 *
 * `initialSystem` (từ `?system=` của trang): chọn sẵn hệ thống khớp `credential_system` hoặc
 * `server_key`, và đưa con trỏ vào ô PAT — người tới từ một việc chờ chỉ còn dán mã.
 */
import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { CheckboxField, SelectInput } from "@/components/admin/adminUi";
import {
  connectionErrorMessage, credentialKeys, endOfDayIso, foreignTenant, mcpCredentialsApi,
  type MyCredentials,
} from "@/lib/mcpCredentialsApi";

/** yyyy-mm-dd của hôm nay + `days` (giờ địa phương) — giá trị cho `<input type="date">`. */
export function dateInDays(days: number, from: Date = new Date()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function CredentialRegisterForm({ data, onDone, initialSystem = "" }: {
  data: MyCredentials; onDone: (m: string) => void; initialSystem?: string;
}) {
  const qc = useQueryClient();
  // hãng ngoài kết nối bằng OAuth ở khối "Hãng ngoài" (mcp-external-gateway T-8)
  const servers = data.servers.filter((s) => s.enabled && s.zone !== "external");
  const preset = initialSystem
    ? servers.find((s) => s.credential_system === initialSystem || s.server_key === initialSystem)?.server_key
    : undefined;
  const [server, setServer] = useState(preset ?? servers[0]?.server_key ?? "");
  // Chỉ khi mở form theo một hệ thống chọn sẵn; ô PAT là việc còn lại duy nhất của người dùng.
  useEffect(() => {
    if (preset) document.getElementById("cred-secret")?.focus();
  }, [preset]);
  const [label, setLabel] = useState("");
  const [secret, setSecret] = useState("");
  const [expiry, setExpiry] = useState(dateInDays(90));
  const [agreed, setAgreed] = useState(false);
  const [alsoOthers, setAlsoOthers] = useState(false);
  const others = (data.tenants ?? []).filter((t) => t !== data.tenant_id);
  const chosen = servers.find((s) => s.server_key === server);
  const serverName = chosen?.display_name ?? server;
  // TD-2089: mỗi hệ thống mang văn bản của đúng loại kết nối (chủ sở hữu / mã cá nhân).
  const consent = chosen?.consent;

  const save = useMutation({
    mutationFn: async () => {
      const body = {
        server_key: server, secret, label: label.trim(), expires_at: endOfDayIso(expiry),
        consent_text_version: consent?.version ?? "",
      };
      const tenant = foreignTenant(data);
      const row = await mcpCredentialsApi.register(tenant ? { ...body, tenant } : body);
      const extra = alsoOthers ? others : [];
      for (const t of extra) await mcpCredentialsApi.register({ ...body, tenant: t });
      return { row, extra };
    },
    onSuccess: ({ row, extra }) => {
      setSecret(""); setLabel(""); setAgreed(false); setAlsoOthers(false);
      const where = extra.length ? ` (cả đơn vị ${extra.join(", ")})` : "";
      onDone(`Đã lưu kết nối “${row.label || serverName}”${where}. Mã truy cập không hiển thị lại.`);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: credentialKeys.all }),
  });

  if (servers.length === 0) {
    return <p className="text-sm text-muted">Chưa có hệ thống nào nhận kết nối cá nhân — quản trị cần bật cho hệ thống trước.</p>;
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (secret.trim() && agreed && server && consent) save.mutate();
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
      {consent && (
        <CheckboxField id="cred-consent" checked={agreed} onChange={(e) => setAgreed(e.target.checked)}
          label={consent.text.replaceAll("{server}", serverName)}
          hint={`Văn bản ủy quyền phiên bản ${consent.version}.`} />
      )}
      {others.length > 0 && (
        <CheckboxField id="cred-also-others" checked={alsoOthers} onChange={(e) => setAlsoOthers(e.target.checked)}
          label={`Đăng ký cùng mã cho cả đơn vị ${others.join(", ")}`}
          hint="Chỉ dùng khi các đơn vị cùng một hệ thống; nếu hệ thống khác nhau, đăng ký mã riêng ở từng đơn vị." />
      )}
      {save.isError && <ErrorNote message={connectionErrorMessage(save.error, "Không lưu được kết nối.")} />}
      <div>
        <Button type="submit" disabled={!secret.trim() || !agreed || !expiry || save.isPending}>
          {save.isPending ? "Đang lưu…" : "Lưu kết nối"}
        </Button>
      </div>
    </form>
  );
}
