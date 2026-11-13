/**
 * Màn "Chuỗi (tenant)" — registry tenant trong Postgres: xem tất cả (kể cả đã
 * tắt), tạo mới, sửa metadata / trạng thái.
 *
 * KHÔNG phải ranh giới bảo mật: request→tenant vẫn bind theo claim `chain` đã
 * xác thực của JWT (`auth.tenant_of`). Ở đây chỉ là metadata (tên hiển thị, nhãn
 * phụ, logo, màu thương hiệu, trạng thái) — mỗi lần ghi đều được ghi kiểm toán.
 * Không có xoá: `status=inactive` là cách rút một tenant khỏi danh sách.
 *
 * "Chuỗi cha" (kb-v2-port R-19) KHÁC phần còn lại: nó quyết định chuỗi con đọc được
 * tài liệu kho văn bản đã xuất bản của chuỗi cha. Server từ chối cha không tồn tại,
 * chính nó, tạo vòng hoặc quá sâu (422) và ghi cạnh cha–con vào kiểm toán.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  adminApi, adminErrorMessage, statusLabel,
  type CreateTenantBody, type TenantMeta, type UpdateTenantBody,
} from "@/lib/adminApi";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { AdminTable, Disclosure, SavedNote, SelectInput } from "@/components/admin/adminUi";

import { t, tNode } from "@/lib/i18n";
import { COLUMNS, MSG } from "./TenantsPanel.messages";
import { enumTitle } from "@/lib/enumLabel";

interface EditDraft {
  display_name: string;
  sub_label: string;
  brand_color: string;
  status: string;
  /** `""` = không có chuỗi cha. */
  parent_slug: string;
}

export function TenantsPanel() {
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [newTenant, setNewTenant] = useState<CreateTenantBody>({ slug: "", display_name: "", sub_label: "" });
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<EditDraft>({
    display_name: "", sub_label: "", brand_color: "", status: "active", parent_slug: "",
  });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });

  const done = (message: string) => {
    setSaved(message);
    setError("");
    qc.invalidateQueries({ queryKey: ["admin", "tenants"] });
  };

  const create = useMutation({
    mutationFn: (body: CreateTenantBody) => adminApi.createTenant(body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => {
      setNewTenant({ slug: "", display_name: "", sub_label: "" });
      setCreateOpen(false);
      done(t(MSG.added));
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.addError))),
  });

  const update = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: UpdateTenantBody }) => adminApi.updateTenant(slug, body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => { setEditing(null); done(t(MSG.updated)); },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.updateError))),
  });

  const openEdit = (row: TenantMeta) => {
    setEditing(row.slug);
    setDraft({
      display_name: row.display_name, sub_label: row.sub_label, brand_color: row.brand_color, status: row.status || "active",
      parent_slug: row.parent_slug ?? "",
    });
    setError("");
    setSaved("");
  };

  const saveEdit = (row: TenantMeta) => {
    const body: UpdateTenantBody = {};
    if (draft.display_name.trim() && draft.display_name !== row.display_name) body.display_name = draft.display_name.trim();
    if (draft.sub_label !== row.sub_label) body.sub_label = draft.sub_label;
    if (draft.brand_color !== row.brand_color) body.brand_color = draft.brand_color;
    if (draft.status !== row.status) body.status = draft.status;
    if (draft.parent_slug !== (row.parent_slug ?? "")) body.parent_slug = draft.parent_slug;
    if (Object.keys(body).length === 0) {
      setError(t(MSG.noChange));
      return;
    }
    update.mutate({ slug: row.slug, body });
  };

  const tenants = tenantsQ.data ?? [];

  if (tenantsQ.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (tenantsQ.isError) {
    return <ErrorNote message={adminErrorMessage(tenantsQ.error, t(MSG.loadError))} />;
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-tenants-heading">
      <h2 id="admin-tenants-heading" className="text-base font-semibold text-ink">{t(MSG.heading, { count: tenants.length })}</h2>
      <p className="text-sm text-muted">
        {tNode(MSG.intro, { strong: (chunks) => <strong>{chunks}</strong> })}
      </p>

      <Disclosure
        id="admin-tenants-create"
        open={createOpen}
        onToggle={() => setCreateOpen((v) => !v)}
        openLabel={t(MSG.openCreate)}
        closeLabel={t(MSG.closeCreate)}
      >
        <Card>
          <form
            className="flex flex-col gap-4"
            aria-label={t(MSG.createForm)}
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate({
                slug: newTenant.slug.trim(),
                display_name: newTenant.display_name.trim(),
                sub_label: newTenant.sub_label?.trim() || undefined,
              });
            }}
          >
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label={t(MSG.colSlug)} id="new-tenant-slug" hint={t(MSG.slugHint)}>
                <TextInput
                  id="new-tenant-slug"
                  value={newTenant.slug}
                  onChange={(e) => setNewTenant((f) => ({ ...f, slug: e.target.value }))}
                  required
                />
              </Field>
              <Field label={t(MSG.colName)} id="new-tenant-name">
                <TextInput
                  id="new-tenant-name"
                  value={newTenant.display_name}
                  onChange={(e) => setNewTenant((f) => ({ ...f, display_name: e.target.value }))}
                  required
                />
              </Field>
              <Field label={t(MSG.colSub)} id="new-tenant-sub" hint={t(MSG.subHint)}>
                <TextInput
                  id="new-tenant-sub"
                  value={newTenant.sub_label ?? ""}
                  onChange={(e) => setNewTenant((f) => ({ ...f, sub_label: e.target.value }))}
                />
              </Field>
            </div>
            <div>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? t(MSG.adding) : t(MSG.createForm)}
              </Button>
            </div>
          </form>
        </Card>
      </Disclosure>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {tenants.length === 0 ? (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      ) : (
        <AdminTable caption={t(MSG.caption)} columns={COLUMNS.map((c) => (c ? t(c) : ""))} minWidth="64rem">
          {tenants.map((row) => (
            <tr key={row.slug} className="border-t border-line-soft align-top">
              <td className="px-4 py-2.5 font-mono text-xs text-ink">{row.slug}</td>
              <td className="px-4 py-2.5">
                {editing === row.slug ? (
                  <TextInput
                    aria-label={t(MSG.nameOf, { slug: row.slug })}
                    value={draft.display_name}
                    onChange={(e) => setDraft((f) => ({ ...f, display_name: e.target.value }))}
                  />
                ) : (
                  <span className="text-ink">{row.display_name || "—"}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === row.slug ? (
                  <TextInput
                    aria-label={t(MSG.subOf, { slug: row.slug })}
                    value={draft.sub_label}
                    onChange={(e) => setDraft((f) => ({ ...f, sub_label: e.target.value }))}
                  />
                ) : (
                  <span className="text-muted">{row.sub_label || "—"}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === row.slug ? (
                  <SelectInput
                    aria-label={t(MSG.parentOf, { slug: row.slug })}
                    value={draft.parent_slug}
                    onChange={(e) => setDraft((f) => ({ ...f, parent_slug: e.target.value }))}
                  >
                    <option value="">{t(MSG.noParent)}</option>
                    {tenants.filter((o) => o.slug !== row.slug).map((o) => (
                      <option key={o.slug} value={o.slug}>{o.slug}</option>
                    ))}
                  </SelectInput>
                ) : (
                  <span className="font-mono text-xs text-muted">{row.parent_slug || "—"}</span>
                )}
              </td>
              <td className="px-4 py-2.5 text-muted">{row.timezone || "—"}</td>
              <td className="px-4 py-2.5">
                {editing === row.slug ? (
                  <SelectInput
                    aria-label={t(MSG.statusOf, { slug: row.slug })}
                    value={draft.status}
                    onChange={(e) => setDraft((f) => ({ ...f, status: e.target.value }))}
                  >
                    <option value="active">{t(MSG.active)}</option>
                    <option value="inactive">{t(MSG.inactive)}</option>
                  </SelectInput>
                ) : (
                  <Badge className={row.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"} title={enumTitle(row.status)}>
                    {statusLabel(row.status)}
                  </Badge>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === row.slug ? (
                  <div className="flex gap-2">
                    <Button type="button" disabled={update.isPending} onClick={() => saveEdit(row)}>
                      {update.isPending ? t(MSG.saving) : t(MSG.save)}
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t(MSG.cancel)}</Button>
                  </div>
                ) : (
                  <Button type="button" variant="ghost" onClick={() => openEdit(row)}>{t(MSG.edit)}</Button>
                )}
              </td>
            </tr>
          ))}
        </AdminTable>
      )}
    </section>
  );
}
