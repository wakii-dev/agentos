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
import { dateInDays } from "./CredentialRegisterForm";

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
      onDone(`Đã lưu kết nối “${row.label || row.account_ref}”. Token không hiển thị lại.`);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: vendorKeys.all }),
  });

  if (data.vendors.length === 0) {
    return <p className="text-sm text-muted">Chưa có hãng ngoài nào được bật cho đơn vị này — quản trị cần thêm hồ sơ hãng và làm mới danh mục.</p>;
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
    <form className="flex flex-col gap-4" aria-label="Kết nối hãng ngoài" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Hãng" id="vendor-server">
          <SelectInput id="vendor-server" value={server} onChange={(e) => { setServer(e.target.value); setAgreed(false); setKind(""); }}>
            {data.vendors.map((v) => <option key={v.server_key} value={v.server_key}>{v.display_name}</option>)}
          </SelectInput>
        </Field>
        <Field label="Tên gợi nhớ" id="vendor-label" hint="Ví dụ: Fanpage FPT Shop (tuỳ chọn).">
          <TextInput id="vendor-label" value={label} maxLength={120} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        {isStatic && (
          <>
            <Field label="Mã tài khoản của hãng" id="vendor-account" hint="Id do hãng cấp (không phải tên hay số điện thoại).">
              <TextInput id="vendor-account" value={accountRef} maxLength={128} autoComplete="off" onChange={(e) => setAccountRef(e.target.value)} />
            </Field>
            {(vendor?.account_kinds.length ?? 0) > 1 && (
              <Field label="Loại tài khoản" id="vendor-kind">
                <SelectInput id="vendor-kind" value={kind || vendor?.account_kinds[0]} onChange={(e) => setKind(e.target.value)}>
                  {vendor?.account_kinds.map((k) => <option key={k} value={k}>{k}</option>)}
                </SelectInput>
              </Field>
            )}
            <Field label="Token hệ thống" id="vendor-secret" hint="Ban công nghệ cấp. Sau khi lưu, token không bao giờ hiển thị lại.">
              <TextInput id="vendor-secret" type="password" autoComplete="off" spellCheck={false}
                value={secret} onChange={(e) => setSecret(e.target.value)} />
            </Field>
            <Field label="Hạn dùng (ngày cuối)" id="vendor-expiry" hint={`Tối đa ${data.max_days} ngày.`}>
              <TextInput id="vendor-expiry" type="date" value={expiry} min={dateInDays(1)} max={dateInDays(data.max_days - 1)}
                onChange={(e) => setExpiry(e.target.value)} />
            </Field>
          </>
        )}
      </div>
      <CheckboxField id="vendor-consent" checked={agreed} onChange={(e) => setAgreed(e.target.checked)}
        label={consent} hint={`Văn bản ủy quyền phiên bản ${data.consent.version}.`} />
      {error && <ErrorNote message={connectionErrorMessage(error, "Không kết nối được hãng.")} />}
      <div>
        <Button type="submit" disabled={!ready || pending}>
          {pending ? "Đang xử lý…" : isStatic ? "Lưu kết nối" : `Kết nối với ${vendor?.display_name ?? server}`}
        </Button>
      </div>
    </form>
  );
}
