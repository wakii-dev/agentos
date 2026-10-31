/**
 * "Kết nối" một tài khoản hãng ngoài (spec mcp-external-gateway T-8 · R-13): chọn hãng, đặt
 * tên gợi nhớ, đồng ý văn bản ủy quyền, rồi:
 *
 * - hãng có OAuth → chuyển sang trang cấp quyền của hãng (chọn Page / OA / shop … ở đó);
 *   hãng đưa trình duyệt về lại trang này và nền tảng hoàn tất (`VendorCallbackNote`);
 * - hãng không có OAuth cho nhà phát triển trực tiếp (vd token người dùng hệ thống) →
 *   nhập mã tài khoản + token MỘT lần; token không bao giờ hiển thị lại.
 *
 * Không có danh sách hãng cứng: mọi hãng là một hồ sơ (`vendor_profiles`) quản trị bật.
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { CheckboxField, SelectInput } from "@/components/admin/adminUi";
import { connectionErrorMessage, endOfDayIso, foreignTenant } from "@/lib/mcpCredentialsApi";
import { vendorKeys, vendorOAuthApi, type VendorConnectionList } from "@/lib/vendorOAuthApi";
import { defineMessages, t } from "@/lib/i18n";
import { dateInDays } from "./CredentialRegisterForm";

const MSG = defineMessages({
  saved: { id: "work.connections.vendor-form.saved", defaultMessage: "Đã lưu kết nối “{name}”. Token không hiển thị lại.", description: "Sau khi lưu token hãng; {name} tên kết nối" },
  noVendors: { id: "work.connections.vendor-form.no-vendors", defaultMessage: "Chưa có hãng ngoài nào được bật cho pháp nhân này — quản trị cần thêm hồ sơ hãng và làm mới danh mục.", description: "Khi chưa có hãng ngoài nào được bật" },
  formAria: { id: "work.connections.vendor-form.form-aria", defaultMessage: "Kết nối hãng ngoài", description: "aria-label form kết nối hãng ngoài" },
  vendor: { id: "work.connections.vendor-form.vendor", defaultMessage: "Hãng", description: "Nhãn ô chọn hãng" },
  label: { id: "work.connections.vendor-form.label", defaultMessage: "Tên gợi nhớ", description: "Nhãn ô tên gợi nhớ" },
  labelHint: { id: "work.connections.vendor-form.label-hint", defaultMessage: "Ví dụ: Fanpage FPT Shop (tuỳ chọn).", description: "Gợi ý ô tên gợi nhớ" },
  account: { id: "work.connections.vendor-form.account", defaultMessage: "Mã tài khoản của hãng", description: "Nhãn ô id tài khoản do hãng cấp" },
  accountHint: { id: "work.connections.vendor-form.account-hint", defaultMessage: "Id do hãng cấp (không phải tên hay số điện thoại).", description: "Gợi ý ô id tài khoản" },
  kind: { id: "work.connections.vendor-form.kind", defaultMessage: "Loại tài khoản", description: "Nhãn ô loại tài khoản" },
  secret: { id: "work.connections.vendor-form.secret", defaultMessage: "Token hệ thống", description: "Nhãn ô token hệ thống của hãng" },
  secretHint: { id: "work.connections.vendor-form.secret-hint", defaultMessage: "Ban công nghệ cấp. Sau khi lưu, token không bao giờ hiển thị lại.", description: "Gợi ý ô token hệ thống" },
  expiry: { id: "work.connections.vendor-form.expiry", defaultMessage: "Hạn dùng (ngày cuối)", description: "Nhãn ô hạn dùng" },
  expiryHint: { id: "work.connections.vendor-form.expiry-hint", defaultMessage: "Tối đa {days} ngày.", description: "Gợi ý ô hạn dùng; {days} số ngày tối đa" },
  consentVersion: { id: "work.connections.vendor-form.consent-version", defaultMessage: "Văn bản ủy quyền phiên bản {version}.", description: "Phiên bản văn bản uỷ quyền; {version} mã phiên bản" },
  error: { id: "work.connections.vendor-form.error", defaultMessage: "Không kết nối được hãng.", description: "Lỗi khi kết nối hãng" },
  pending: { id: "work.connections.vendor-form.pending", defaultMessage: "Đang xử lý…", description: "Nút gửi khi đang xử lý" },
  save: { id: "work.connections.vendor-form.save", defaultMessage: "Lưu kết nối", description: "Nút lưu kết nối token" },
  connectTo: { id: "work.connections.vendor-form.connect-to", defaultMessage: "Kết nối với {vendor}", description: "Nút chuyển sang trang cấp quyền OAuth của hãng; {vendor} tên hãng" },
});

/** Rời Portal sang trang cấp quyền của HÃNG (URL ngoài) — không phải điều hướng nội bộ. */
export function goToVendor(url: string): void {
  // rules §3.7: external redirect (vendor consent page), not intra-app navigation.
  window.location.assign(url);
}

export function VendorConnectForm({ data, onDone }: { data: VendorConnectionList; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const [server, setServer] = useState(data.vendors[0]?.server_key ?? "");
  const [label, setLabel] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [accountRef, setAccountRef] = useState("");
  const [secret, setSecret] = useState("");
  const [expiry, setExpiry] = useState(dateInDays(60));
  const vendor = data.vendors.find((v) => v.server_key === server);
  const [kind, setKind] = useState("");
  const tenant = foreignTenant(data);
  const consent = data.consent.text.replace("{vendor}", vendor?.display_name ?? server);

  const start = useMutation({
    mutationFn: () => vendorOAuthApi.start(server, {
      consent_text_version: data.consent.version, label: label.trim(), ...(tenant ? { tenant } : {}),
    }),
    onSuccess: (r) => goToVendor(r.authorize_url),
  });
  const saveToken = useMutation({
    mutationFn: () => vendorOAuthApi.staticToken(server, {
      account_ref: accountRef.trim(), account_kind: kind || vendor?.account_kinds[0], secret,
      expires_at: endOfDayIso(expiry), label: label.trim(), consent_text_version: data.consent.version,
      ...(tenant ? { tenant } : {}),
    }),
    onSuccess: (row) => {
      setSecret(""); setAccountRef(""); setAgreed(false);
      onDone(t(MSG.saved, { name: row.label || row.account_ref }));
    },
    onSettled: () => qc.invalidateQueries({ queryKey: vendorKeys.all }),
  });

  if (data.vendors.length === 0) {
    return <p className="text-sm text-muted">{t(MSG.noVendors)}</p>;
  }
  const isStatic = vendor?.mode === "static_token";
  const ready = agreed && !!server && (!isStatic || (!!accountRef.trim() && !!secret.trim() && !!expiry));
  const pending = start.isPending || saveToken.isPending;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    if (isStatic) saveToken.mutate(); else start.mutate();
  };
  const error = start.error ?? saveToken.error;

  return (
    <form className="flex flex-col gap-4" aria-label={t(MSG.formAria)} onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t(MSG.vendor)} id="vendor-server">
          <SelectInput id="vendor-server" value={server} onChange={(e) => { setServer(e.target.value); setAgreed(false); setKind(""); }}>
            {data.vendors.map((v) => <option key={v.server_key} value={v.server_key}>{v.display_name}</option>)}
          </SelectInput>
        </Field>
        <Field label={t(MSG.label)} id="vendor-label" hint={t(MSG.labelHint)}>
          <TextInput id="vendor-label" value={label} maxLength={120} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        {isStatic && (
          <>
            <Field label={t(MSG.account)} id="vendor-account" hint={t(MSG.accountHint)}>
              <TextInput id="vendor-account" value={accountRef} maxLength={128} autoComplete="off" onChange={(e) => setAccountRef(e.target.value)} />
            </Field>
            {(vendor?.account_kinds.length ?? 0) > 1 && (
              <Field label={t(MSG.kind)} id="vendor-kind">
                <SelectInput id="vendor-kind" value={kind || vendor?.account_kinds[0]} onChange={(e) => setKind(e.target.value)}>
                  {vendor?.account_kinds.map((k) => <option key={k} value={k}>{k}</option>)}
                </SelectInput>
              </Field>
            )}
            <Field label={t(MSG.secret)} id="vendor-secret" hint={t(MSG.secretHint)}>
              <TextInput id="vendor-secret" type="password" autoComplete="off" spellCheck={false}
                value={secret} onChange={(e) => setSecret(e.target.value)} />
            </Field>
            <Field label={t(MSG.expiry)} id="vendor-expiry" hint={t(MSG.expiryHint, { days: data.max_days })}>
              <TextInput id="vendor-expiry" type="date" value={expiry} min={dateInDays(1)} max={dateInDays(data.max_days - 1)}
                onChange={(e) => setExpiry(e.target.value)} />
            </Field>
          </>
        )}
      </div>
      <CheckboxField id="vendor-consent" checked={agreed} onChange={(e) => setAgreed(e.target.checked)}
        label={consent} hint={t(MSG.consentVersion, { version: data.consent.version })} />
      {error && <ErrorNote message={connectionErrorMessage(error, t(MSG.error))} />}
      <div>
        <Button type="submit" disabled={!ready || pending}>
          {pending ? t(MSG.pending) : isStatic ? t(MSG.save) : t(MSG.connectTo, { vendor: vendor?.display_name ?? server })}
        </Button>
      </div>
    </form>
  );
}
