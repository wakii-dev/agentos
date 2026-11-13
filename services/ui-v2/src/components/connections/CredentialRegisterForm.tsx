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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  saved: { id: "work.connections.register.saved", defaultMessage: "Đã lưu kết nối “{name}”. Mã truy cập không hiển thị lại.", description: "Sau khi lưu kết nối; {name} tên kết nối" },
  savedUnits: { id: "work.connections.register.saved-units", defaultMessage: "Đã lưu kết nối “{name}” (cả pháp nhân {units}). Mã truy cập không hiển thị lại.", description: "Sau khi lưu kết nối cho cả các pháp nhân khác; {name} tên kết nối, {units} danh sách mã pháp nhân" },
  noServers: { id: "work.connections.register.no-servers", defaultMessage: "Chưa có hệ thống nào nhận kết nối cá nhân — quản trị cần bật cho hệ thống trước.", description: "Khi chưa có hệ thống nào nhận mã cá nhân" },
  formAria: { id: "work.connections.register.form-aria", defaultMessage: "Đăng ký kết nối", description: "aria-label form đăng ký kết nối" },
  system: { id: "work.connections.register.system", defaultMessage: "Hệ thống", description: "Nhãn ô chọn hệ thống" },
  label: { id: "work.connections.register.label", defaultMessage: "Tên gợi nhớ", description: "Nhãn ô tên gợi nhớ của kết nối" },
  labelHint: { id: "work.connections.register.label-hint", defaultMessage: "Ví dụ: Jira của tôi (tuỳ chọn).", description: "Gợi ý ô tên gợi nhớ" },
  secret: { id: "work.connections.register.secret", defaultMessage: "Mã truy cập cá nhân (PAT)", description: "Nhãn ô mã truy cập cá nhân" },
  secretHint: { id: "work.connections.register.secret-hint", defaultMessage: "Dán mã lấy từ hệ thống. Sau khi lưu, mã không bao giờ hiển thị lại.", description: "Gợi ý ô mã truy cập" },
  expiry: { id: "work.connections.register.expiry", defaultMessage: "Hạn dùng (ngày cuối)", description: "Nhãn ô hạn dùng" },
  expiryHint: { id: "work.connections.register.expiry-hint", defaultMessage: "Tối đa {days} ngày; hệ thống nhắc trước 7 ngày.", description: "Gợi ý ô hạn dùng; {days} số ngày tối đa" },
  consentVersion: { id: "work.connections.register.consent-version", defaultMessage: "Văn bản ủy quyền phiên bản {version}.", description: "Phiên bản văn bản uỷ quyền; {version} mã phiên bản" },
  alsoOthers: { id: "work.connections.register.also-others", defaultMessage: "Đăng ký cùng mã cho cả pháp nhân {units}", description: "Ô chọn đăng ký cùng mã cho các pháp nhân khác; {units} danh sách mã pháp nhân" },
  alsoOthersHint: { id: "work.connections.register.also-others-hint", defaultMessage: "Chỉ dùng khi các pháp nhân dùng chung một hệ thống; nếu hệ thống khác nhau, đăng ký mã riêng ở từng pháp nhân.", description: "Gợi ý ô đăng ký cho các pháp nhân khác" },
  multi: { id: "work.connections.register.multi", defaultMessage: "Tôi làm việc ở nhiều đơn vị", description: "Ô bật đăng ký cùng mã cho nhiều đơn vị (người làm việc xuyên đơn vị)" },
  multiHint: { id: "work.connections.register.multi-hint", defaultMessage: "Tick các đơn vị anh chị được phép làm việc. Mỗi đơn vị giữ một bản riêng; đổi mã hoặc thu hồi áp cho tất cả.", description: "Gợi ý ô làm việc ở nhiều đơn vị" },
  multiLegend: { id: "work.connections.register.multi-legend", defaultMessage: "Đơn vị dùng thêm mã này", description: "Tiêu đề nhóm ô chọn đơn vị" },
  multiConfirm: { id: "work.connections.register.multi-confirm", defaultMessage: "Tôi xác nhận được phép làm việc ở các đơn vị đã chọn.", description: "Ô xác nhận khi đăng ký cho nhiều đơn vị" },
  saveError: { id: "work.connections.register.save-error", defaultMessage: "Không lưu được kết nối.", description: "Lỗi khi lưu kết nối" },
  saving: { id: "work.connections.register.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  save: { id: "work.connections.register.save", defaultMessage: "Lưu kết nối", description: "Nút lưu kết nối" },
});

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
  const [autoAgreed, setAutoAgreed] = useState(false);
  const [alsoOthers, setAlsoOthers] = useState(false);
  const others = (data.tenants ?? []).filter((t) => t !== data.tenant_id);
  // cross-tenant-person-pat R-1: tick thêm đơn vị (tự do); một yêu cầu, server ghi mỗi đơn vị một bản.
  const selectable = (data.tenants_selectable ?? []).filter((x) => x !== data.tenant_id);
  const [multi, setMulti] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [multiOk, setMultiOk] = useState(false);
  const extraTenants = multi ? picked : [];
  const toggle = (x: string, on: boolean) => setPicked((p) => (on ? [...p, x] : p.filter((y) => y !== x)));
  const chosen = servers.find((s) => s.server_key === server);
  const serverName = chosen?.display_name ?? server;
  // TD-2089: mỗi hệ thống mang văn bản của đúng loại kết nối (chủ sở hữu / mã cá nhân).
  const consent = chosen?.consent;
  // ams-w1-03-monitor-pat-auto R-3: ủy quyền comment tự động là tuỳ chọn, thêm trên văn bản bắt buộc.
  const autoConsent = chosen?.auto_consent ?? null;

  const save = useMutation({
    mutationFn: async () => {
      const body = {
        server_key: server, secret, label: label.trim(), expires_at: endOfDayIso(expiry),
        consent_text_version: (autoConsent && autoAgreed ? autoConsent.version : consent?.version) ?? "",
      };
      const tenant = foreignTenant(data);
      const withTenants = extraTenants.length ? { ...body, tenants: extraTenants } : body;
      const row = await mcpCredentialsApi.register(tenant ? { ...withTenants, tenant } : withTenants);
      const extra = alsoOthers ? others : [];
      for (const t of extra) await mcpCredentialsApi.register({ ...body, tenant: t });
      return { row, extra: [...extraTenants, ...extra] };
    },
    onSuccess: ({ row, extra }) => {
      setSecret(""); setLabel(""); setAgreed(false); setAutoAgreed(false); setAlsoOthers(false);
      setMulti(false); setPicked([]); setMultiOk(false);
      const name = row.label || serverName;
      onDone(extra.length ? t(MSG.savedUnits, { name, units: extra.join(", ") }) : t(MSG.saved, { name }));
    },
    onSettled: () => qc.invalidateQueries({ queryKey: credentialKeys.all }),
  });

  if (servers.length === 0) {
    return <p className="text-sm text-muted">{t(MSG.noServers)}</p>;
  }

  const multiReady = !multi || (picked.length > 0 && multiOk);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (secret.trim() && agreed && server && consent && multiReady) save.mutate();
  };

  return (
    <form className="flex flex-col gap-4" aria-label={t(MSG.formAria)} onSubmit={submit}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label={t(MSG.system)} id="cred-server">
          <SelectInput id="cred-server" value={server} onChange={(e) => { setServer(e.target.value); setAgreed(false); setAutoAgreed(false); }}>
            {servers.map((s) => <option key={s.server_key} value={s.server_key}>{s.display_name}</option>)}
          </SelectInput>
        </Field>
        <Field label={t(MSG.label)} id="cred-label" hint={t(MSG.labelHint)}>
          <TextInput id="cred-label" value={label} maxLength={120} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <Field label={t(MSG.secret)} id="cred-secret" hint={t(MSG.secretHint)}>
          <TextInput id="cred-secret" type="password" autoComplete="off" spellCheck={false}
            value={secret} onChange={(e) => setSecret(e.target.value)} />
        </Field>
        <Field label={t(MSG.expiry)} id="cred-expiry" hint={t(MSG.expiryHint, { days: data.max_days })}>
          <TextInput id="cred-expiry" type="date" value={expiry} min={dateInDays(1)} max={dateInDays(data.max_days - 1)}
            onChange={(e) => setExpiry(e.target.value)} />
        </Field>
      </div>
      {consent && (
        <CheckboxField id="cred-consent" checked={agreed} onChange={(e) => setAgreed(e.target.checked)}
          label={consent.text.replaceAll("{server}", serverName)}
          hint={t(MSG.consentVersion, { version: consent.version })} />
      )}
      {consent && autoConsent && (
        <CheckboxField id="cred-auto-consent" checked={autoAgreed} onChange={(e) => setAutoAgreed(e.target.checked)}
          label={autoConsent.text.replaceAll("{server}", serverName)}
          hint={t(MSG.consentVersion, { version: autoConsent.version })} />
      )}
      {others.length > 0 && (
        <CheckboxField id="cred-also-others" checked={alsoOthers} onChange={(e) => setAlsoOthers(e.target.checked)}
          label={t(MSG.alsoOthers, { units: others.join(", ") })}
          hint={t(MSG.alsoOthersHint)} />
      )}
      {selectable.length > 0 && (
        <CheckboxField id="cred-multi" checked={multi} onChange={(e) => setMulti(e.target.checked)}
          label={t(MSG.multi)} hint={t(MSG.multiHint)} />
      )}
      {multi && (
        <fieldset className="flex flex-col gap-2 rounded-md border border-line p-3">
          <legend className="px-1 text-sm text-muted">{t(MSG.multiLegend)}</legend>
          {selectable.map((x) => (
            <CheckboxField key={x} id={`cred-tenant-${x}`} checked={picked.includes(x)}
              onChange={(e) => toggle(x, e.target.checked)} label={x} />
          ))}
          <CheckboxField id="cred-multi-confirm" checked={multiOk} onChange={(e) => setMultiOk(e.target.checked)}
            label={t(MSG.multiConfirm)} />
        </fieldset>
      )}
      {save.isError && <ErrorNote message={connectionErrorMessage(save.error, t(MSG.saveError))} />}
      <div>
        <Button type="submit" disabled={!secret.trim() || !agreed || !expiry || !multiReady || save.isPending}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
      </div>
    </form>
  );
}
