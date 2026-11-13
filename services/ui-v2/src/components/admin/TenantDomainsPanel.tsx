/**
 * "Lĩnh vực & tuân thủ" — gán lĩnh vực cho từng chuỗi (tenant).
 *
 * Quy ước của backend: **không có dòng nào ⇒ tenant được dùng MỌI lĩnh vực**.
 * Đó là điểm dễ hiểu sai nhất ở màn này (một bảng trống không có nghĩa là
 * "không được dùng gì"), nên nói thẳng trên UI.
 *
 * `PUT /admin/tenant-domains` là upsert một ràng buộc (tenant, domain) — bật/tắt
 * từng lĩnh vực, có ghi kiểm toán.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { Button, ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";

import { t, tNode } from "@/lib/i18n";
import { COLUMNS, MSG } from "./TenantDomainsPanel.messages";

export function TenantDomainsPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const domainsQ = useQuery({ queryKey: ["admin", "domains"], queryFn: () => adminApi.adminListDomains() });
  const bindingsQ = useQuery({
    queryKey: ["admin", "tenant-domains", tenantId],
    queryFn: () => adminApi.listTenantDomains(tenantId),
    enabled: Boolean(tenantId),
  });

  // Chọn sẵn chuỗi đầu tiên khi danh sách về, để bảng không đứng trống vô nghĩa.
  // Dep là `tenantsQ.data` (định danh ổn định của TanStack Query), không phải một
  // biểu thức `?? []` mới mỗi lần render.
  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);
  const tenants = tenantRows ?? [];

  const setBinding = useMutation({
    mutationFn: ({ domainId, enabled }: { domainId: string; enabled: boolean }) =>
      adminApi.setTenantDomain(tenantId, domainId, enabled),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (b) => {
      setSaved(t(MSG.saved, { state: b.enabled ? "on" : "off", domain: b.domain_id, entity: b.tenant_id }));
      qc.invalidateQueries({ queryKey: ["admin", "tenant-domains", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const bindings = bindingsQ.data ?? [];
  const domains = domainsQ.data ?? [];
  const bindingOf = (slug: string) => bindings.find((b) => b.domain_id === slug);

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-tenant-domains-heading">
      <h2 id="admin-tenant-domains-heading" className="text-base font-semibold text-ink">
        {t(MSG.heading)}
      </h2>

      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(MSG.tenant)} id="tenant-domains-tenant">
          <SelectInput
            id="tenant-domains-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); }}
          >
            {tenants.map((tn) => (
              <option key={tn.slug} value={tn.slug}>{tn.sub_label || tn.display_name || tn.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>

      {bindings.length === 0 && !bindingsQ.isLoading && (
        <div className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info">
          {tNode(MSG.emptyNote, { strong: (chunks) => <strong>{chunks}</strong> })}
        </div>
      )}

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {bindingsQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {bindingsQ.isError && (
        <ErrorNote message={adminErrorMessage(bindingsQ.error, t(MSG.loadError))} />
      )}

      {tenantId && !bindingsQ.isLoading && domains.length > 0 && (
        <AdminTable caption={t(MSG.caption)} columns={COLUMNS.map((c) => (c ? t(c) : ""))} minWidth="44rem">
          {domains.map((d) => {
            const b = bindingOf(d.slug);
            const enabled = b?.enabled ?? false;
            return (
              <tr key={d.slug} className="border-t border-line-soft align-top">
                <td className="px-4 py-2.5">
                  <div className="text-ink" data-i18n="user-content">{d.name}</div>
                  <div className="font-mono text-xs text-muted">{d.slug}</div>
                </td>
                <td className="px-4 py-2.5 text-muted">
                  {b ? (enabled ? t(MSG.on) : t(MSG.off)) : t(MSG.unbound)}
                </td>
                <td className="px-4 py-2.5">
                  <Button
                    type="button"
                    variant={enabled ? "danger" : "ghost"}
                    disabled={setBinding.isPending}
                    onClick={() => setBinding.mutate({ domainId: d.slug, enabled: !enabled })}
                  >
                    {enabled ? t(MSG.disable) : t(MSG.enable)}
                  </Button>
                </td>
              </tr>
            );
          })}
        </AdminTable>
      )}
    </section>
  );
}
