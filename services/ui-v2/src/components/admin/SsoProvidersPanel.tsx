/**
 * Panel "Đăng nhập SSO" trên `/admin/settings` (spec v3-sso-login R-8 / T-8).
 *
 * Danh sách IdP công ty có nút trên `/login` (alias · nhãn · bật/tắt · thứ tự).
 * Lưu ở DB cấp nền tảng qua `/admin/sso-providers` (quyền `admin_flags.manage`),
 * có hiệu lực ngay, mọi thay đổi được ghi kiểm toán. Không có xoá: TẮT là cách
 * gỡ một IdP (soft-delete). Khi `source="env"` danh sách vẫn là seed môi trường —
 * lần lưu đầu tiên chép seed + thay đổi vào DB.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminErrorMessage } from "@/lib/adminApi";
import { LABEL_MAX, ORDER_MAX, ssoApi, type SsoProvider, type UpdateSsoProviderBody } from "@/lib/ssoApi";
import { Badge, Button, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { AdminTable, CheckboxField, SavedNote } from "@/components/admin/adminUi";
import { SsoProviderCreateForm } from "@/components/admin/SsoProviderCreateForm";

const QK = ["admin", "sso-providers"] as const;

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
      setSaved(`Đã lưu “${p.label}” (${p.alias}).`);
      qc.invalidateQueries({ queryKey: QK });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được nhà cung cấp SSO.")),
  });

  const onCreated = (p: SsoProvider) => {
    setError("");
    setSaved(`Đã thêm “${p.label}” (${p.alias}).`);
    qc.invalidateQueries({ queryKey: QK });
  };

  const rows = listQ.data?.providers ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-sso-heading">
      <h2 id="admin-sso-heading" className="text-base font-semibold text-ink">Đăng nhập SSO</h2>
      <p className="text-sm text-muted">
        Mỗi nhà cung cấp đang bật là một nút “Đăng nhập …” trên trang đăng nhập, theo thứ tự tăng dần.
        Thay đổi có hiệu lực ngay và được ghi kiểm toán. Muốn gỡ một nhà cung cấp thì tắt nó.
      </p>
      {listQ.data?.source === "env" && (
        <p className="text-xs text-status-warn" role="note">
          Chưa lưu trên Portal — đang dùng giá trị môi trường. Lần lưu đầu tiên sẽ chép danh sách này vào cấu hình nền tảng.
        </p>
      )}

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {listQ.isLoading && <Spinner label="Đang tải nhà cung cấp SSO…" />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, "Không tải được nhà cung cấp SSO.")} />}

      {listQ.isSuccess && rows.length === 0 && (
        <p className="text-sm text-muted">Chưa có nhà cung cấp nào — trang đăng nhập chỉ có form mật khẩu.</p>
      )}
      {rows.length > 0 && (
        <AdminTable caption="Nhà cung cấp SSO" columns={["Alias", "Nhãn", "Thứ tự", "Trạng thái", ""]} minWidth="44rem">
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
  useEffect(() => { setLabel(provider.label); setOrder(String(provider.order)); }, [provider.label, provider.order]);

  const dirty = label.trim() !== provider.label || Number(order) !== provider.order;
  // `order` là số nguyên (schema `SsoProvider.order: integer`) — "1.5" sẽ bị core trả 422.
  const valid = label.trim().length > 0 && order.trim() !== "" && Number.isInteger(Number(order))
    && Number(order) >= 0 && Number(order) <= ORDER_MAX;
  const id = `sso-${provider.alias}`;

  const save = () => {
    const body: UpdateSsoProviderBody = {};
    if (label.trim() !== provider.label) body.label = label.trim();
    if (Number(order) !== provider.order) body.order = Number(order);
    onSave(body);
  };

  return (
    <tr className="border-t border-line align-middle">
      <td className="px-4 py-3 font-mono text-xs text-ink">{provider.alias}</td>
      <td className="px-4 py-3">
        <TextInput
          id={`${id}-label`} aria-label={`Nhãn của ${provider.alias}`} value={label} maxLength={LABEL_MAX}
          className="w-full" onChange={(e) => setLabel(e.target.value)}
        />
      </td>
      <td className="px-4 py-3">
        <TextInput
          id={`${id}-order`} aria-label={`Thứ tự của ${provider.alias}`} type="number" min={0} max={ORDER_MAX}
          value={order} className="w-24" onChange={(e) => setOrder(e.target.value)}
        />
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center gap-2">
          <CheckboxField
            id={`${id}-enabled`} label="Bật" checked={provider.enabled} disabled={busy}
            onChange={(e) => onSave({ enabled: e.target.checked })}
          />
          <Badge className={provider.enabled ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
            {provider.enabled ? "Đang hiện" : "Đã tắt"}
          </Badge>
        </div>
      </td>
      <td className="px-4 py-3 text-right">
        <Button type="button" variant="ghost" disabled={busy || !dirty || !valid} onClick={save}
          aria-label={`Lưu ${provider.alias}`}>
          Lưu
        </Button>
      </td>
    </tr>
  );
}
