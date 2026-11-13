/**
 * Panel "Đăng nhập SSO" trên `/admin/settings` (spec v3-sso-login R-8 / T-8).
 *
 * Danh sách IdP công ty có nút trên `/login` (alias · nhãn · bật/tắt · thứ tự).
 * Lưu ở DB cấp nền tảng qua `/admin/sso-providers` (quyền `admin_flags.manage`),
 * có hiệu lực ngay, mọi thay đổi được ghi kiểm toán. Không có xoá: TẮT là cách
 * gỡ một IdP (soft-delete). Cột "Mã đơn vị bên IdP" (R-9) là cookie `tenantId` mà
 * BFF gửi kèm khi bấm nút của IdP đó; để trống = không gửi. Khi `source="env"` danh sách vẫn là seed môi trường —
 * lần lưu đầu tiên chép seed + thay đổi vào DB.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  LABEL_MAX, ORDER_MAX, TENANT_HINT_MAX, TENANT_HINT_PATTERN, ssoApi,
  type SsoProvider, type UpdateSsoProviderBody,
} from "@/lib/ssoApi";
import { Badge, Button, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { AdminTable, CheckboxField, SavedNote } from "@/components/admin/adminUi";
import { SsoProviderCreateForm } from "@/components/admin/SsoProviderCreateForm";
import { t } from "@/lib/i18n";
import { COLUMNS, MSG } from "./SsoProvidersPanel.messages";

const QK = ["admin", "sso-providers"] as const;
const TENANT_HINT_RE = new RegExp(TENANT_HINT_PATTERN);

export function SsoProvidersPanel() {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const listQ = useQuery({ queryKey: QK, queryFn: () => ssoApi.listProviders() });

  const update = useMutation({
    mutationFn: ({ alias, body }: { alias: string; body: UpdateSsoProviderBody }) =>
      ssoApi.updateProvider(alias, body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (p) => {
      setSaved(t(MSG.saved, { label: p.label, alias: p.alias }));
      qc.invalidateQueries({ queryKey: QK });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const onCreated = (p: SsoProvider) => {
    setError("");
    setSaved(t(MSG.added, { label: p.label, alias: p.alias }));
    qc.invalidateQueries({ queryKey: QK });
  };

  const rows = listQ.data?.providers ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-sso-heading">
      <h2 id="admin-sso-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
      <p className="text-sm text-muted">
        {t(MSG.intro)}
      </p>
      {listQ.data?.source === "env" && (
        <p className="text-xs text-status-warn" role="note">
          {t(MSG.envNote)}
        </p>
      )}

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {listQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, t(MSG.loadError))} />}

      {listQ.isSuccess && rows.length === 0 && (
        <p className="text-sm text-muted">{t(MSG.empty)}</p>
      )}
      {rows.length > 0 && (
        <AdminTable caption={t(MSG.caption)} columns={COLUMNS.map((c) => (c ? t(c) : ""))} minWidth="56rem">
          {rows.map((p) => (
            <SsoProviderRow
              key={p.alias} provider={p} busy={update.isPending}
              onSave={(body) => update.mutate({ alias: p.alias, body })}
            />
          ))}
        </AdminTable>
      )}

      <SsoProviderCreateForm onCreated={onCreated} />
    </section>
  );
}

function SsoProviderRow({
  provider, busy, onSave,
}: { provider: SsoProvider; busy: boolean; onSave: (body: UpdateSsoProviderBody) => void }) {
  const [label, setLabel] = useState(provider.label);
  const [order, setOrder] = useState(String(provider.order));
  const [hint, setHint] = useState(provider.tenant_hint ?? "");
  useEffect(() => {
    setLabel(provider.label); setOrder(String(provider.order)); setHint(provider.tenant_hint ?? "");
  }, [provider.label, provider.order, provider.tenant_hint]);

  // Mã đơn vị: rỗng (sau trim) = null = không gửi cookie `tenantId` (R-9).
  const hintValue = hint.trim() || null;
  const hintChanged = hintValue !== (provider.tenant_hint ?? null);
  const hintValid = hintValue === null || TENANT_HINT_RE.test(hintValue);
  const dirty = label.trim() !== provider.label || Number(order) !== provider.order || hintChanged;
  // `order` là số nguyên (schema `SsoProvider.order: integer`) — "1.5" sẽ bị core trả 422.
  const valid = label.trim().length > 0 && order.trim() !== "" && Number.isInteger(Number(order))
    && Number(order) >= 0 && Number(order) <= ORDER_MAX && hintValid;
  const id = `sso-${provider.alias}`;

  const save = () => {
    const body: UpdateSsoProviderBody = {};
    if (label.trim() !== provider.label) body.label = label.trim();
    if (Number(order) !== provider.order) body.order = Number(order);
    if (hintChanged) body.tenant_hint = hintValue;
    onSave(body);
  };

  return (
    <tr className="border-t border-line align-middle">
      <td className="px-4 py-3 font-mono text-xs text-ink">{provider.alias}</td>
      <td className="px-4 py-3">
        <TextInput
          id={`${id}-label`} aria-label={t(MSG.labelOf, { alias: provider.alias })} value={label} maxLength={LABEL_MAX}
          className="w-full" onChange={(e) => setLabel(e.target.value)}
        />
      </td>
      <td className="px-4 py-3">
        <TextInput
          id={`${id}-order`} aria-label={t(MSG.orderOf, { alias: provider.alias })} type="number" min={0} max={ORDER_MAX}
          value={order} className="w-24" onChange={(e) => setOrder(e.target.value)}
        />
      </td>
      <td className="px-4 py-3">
        <TextInput
          id={`${id}-tenant`} aria-label={t(MSG.tenantOf, { alias: provider.alias })} value={hint}
          pattern={TENANT_HINT_PATTERN} maxLength={TENANT_HINT_MAX} placeholder={t(MSG.tenantPlaceholder)}
          aria-invalid={hintValid ? undefined : true} className="w-40 font-mono"
          onChange={(e) => setHint(e.target.value)}
        />
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center gap-2">
          <CheckboxField
            id={`${id}-enabled`} label={t(MSG.enable)} checked={provider.enabled} disabled={busy}
            onChange={(e) => onSave({ enabled: e.target.checked })}
          />
          <Badge className={provider.enabled ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
            {provider.enabled ? t(MSG.shown) : t(MSG.off)}
          </Badge>
        </div>
      </td>
      <td className="px-4 py-3 text-right">
        <Button type="button" variant="ghost" disabled={busy || !dirty || !valid} onClick={save}
          aria-label={t(MSG.saveOf, { alias: provider.alias })}>
          {t(MSG.save)}
        </Button>
      </td>
    </tr>
  );
}
