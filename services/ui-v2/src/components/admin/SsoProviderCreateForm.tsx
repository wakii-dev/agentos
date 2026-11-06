/**
 * Form "Thêm nhà cung cấp SSO" (spec v3-sso-login R-8) — con của `SsoProvidersPanel`.
 *
 * Server là nơi DUY NHẤT biết alias có trên realm hay không (broker endpoint):
 * 422 `field=alias` ⇒ lỗi gắn ngay vào ô alias (`aria-invalid` + `aria-describedby`);
 * 409 trùng cũng gắn vào alias; 422 `tenant_hint` (sai mẫu, R-9) ⇒ lỗi gắn vào ô mã
 * đơn vị; 503 Keycloak ⇒ ghi chú lỗi chung, "chưa lưu gì".
 */
import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  apiErrorField, IDP_ALIAS_PATTERN, isAliasFieldError, LABEL_MAX, ORDER_MAX,
  TENANT_HINT_MAX, TENANT_HINT_PATTERN, ssoApi, type SsoProvider,
} from "@/lib/ssoApi";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { CheckboxField } from "@/components/admin/adminUi";
import { t } from "@/lib/i18n";
import { MSG } from "./SsoProvidersPanel.messages";

export function SsoProviderCreateForm({ onCreated }: { onCreated: (p: SsoProvider) => void }) {
  const [alias, setAlias] = useState("");
  const [label, setLabel] = useState("");
  const [order, setOrder] = useState("");
  const [tenantHint, setTenantHint] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [aliasError, setAliasError] = useState("");
  const [tenantError, setTenantError] = useState("");
  const [error, setError] = useState("");

  const create = useMutation({
    mutationFn: () => ssoApi.createProvider({
      alias: alias.trim(),
      label: label.trim(),
      enabled,
      ...(order.trim() ? { order: Number(order) } : {}),
      ...(tenantHint.trim() ? { tenant_hint: tenantHint.trim() } : {}),
    }),
    onMutate: () => { setAliasError(""); setTenantError(""); setError(""); },
    onSuccess: (p) => {
      setAlias(""); setLabel(""); setOrder(""); setTenantHint(""); setEnabled(true);
      onCreated(p);
    },
    onError: (e) => {
      const msg = adminErrorMessage(e, t(MSG.addError));
      if (isAliasFieldError(e)) setAliasError(msg);
      // Lỗi validate của FastAPI không có `detail` dạng chữ ⇒ dùng câu riêng của ô này.
      else if (apiErrorField(e) === "tenant_hint") setTenantError(t(MSG.tenantInvalid));
      else setError(msg);
    },
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <Card>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" aria-labelledby="sso-create-heading">
        <h3 id="sso-create-heading" className="text-sm font-semibold text-ink">{t(MSG.createHeading)}</h3>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label={t(MSG.aliasLabel)} id="sso-new-alias" hint={t(MSG.aliasHint)}>
            <TextInput
              id="sso-new-alias" value={alias} required pattern={IDP_ALIAS_PATTERN} maxLength={64}
              className="font-mono"
              aria-invalid={aliasError ? true : undefined}
              aria-describedby={aliasError ? "sso-new-alias-error" : undefined}
              onChange={(e) => { setAlias(e.target.value); setAliasError(""); }}
            />
          </Field>
          <Field label={t(MSG.btnLabel)} id="sso-new-label" hint={t(MSG.btnLabelHint)}>
            <TextInput
              id="sso-new-label" value={label} required maxLength={LABEL_MAX}
              onChange={(e) => setLabel(e.target.value)}
            />
          </Field>
          <Field label={t(MSG.colOrder)} id="sso-new-order" hint={t(MSG.orderHint)}>
            <TextInput
              id="sso-new-order" type="number" min={0} max={ORDER_MAX} value={order}
              onChange={(e) => setOrder(e.target.value)}
            />
          </Field>
          <Field label={t(MSG.colTenant)} id="sso-new-tenant" hint={t(MSG.tenantHint)}>
            <TextInput
              id="sso-new-tenant" value={tenantHint} pattern={TENANT_HINT_PATTERN} maxLength={TENANT_HINT_MAX}
              className="font-mono"
              aria-invalid={tenantError ? true : undefined}
              aria-describedby={tenantError ? "sso-new-tenant-error" : undefined}
              onChange={(e) => { setTenantHint(e.target.value); setTenantError(""); }}
            />
          </Field>
        </div>
        {aliasError && (
          <p id="sso-new-alias-error" className="text-sm text-status-err" role="alert">{aliasError}</p>
        )}
        {tenantError && (
          <p id="sso-new-tenant-error" className="text-sm text-status-err" role="alert">{tenantError}</p>
        )}
        <CheckboxField
          id="sso-new-enabled" label={t(MSG.enableNow)}
          checked={enabled} onChange={(e) => setEnabled(e.target.checked)}
        />
        {error && <ErrorNote message={error} />}
        <div>
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? t(MSG.checking) : t(MSG.createHeading)}
          </Button>
        </div>
      </form>
    </Card>
  );
}
