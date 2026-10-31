/**
 * Màn "Phòng ban" — danh mục phòng ban (SoT trong Postgres) + tạo + sửa.
 *
 * Mỗi dòng mang `domain` (lĩnh vực) để các bề mặt khác map phòng ban → lĩnh vực
 * từ DB chứ không đoán theo tên. Không có xoá cứng: tắt `enabled` là cách ẩn
 * một phòng ban (xoá mềm — rules §5.3).
 *
 * `PUT` chỉ gửi các trường THỰC SỰ đổi: backend từ chối patch rỗng (422) và
 * `model_dump(exclude_none=True)` nên gửi `null` là vô nghĩa.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  adminApi, adminErrorMessage, type CreateDepartmentBody, type Department, type UpdateDepartmentBody,
} from "@/lib/adminApi";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { AdminTable, Disclosure, SavedNote, SelectInput } from "@/components/admin/adminUi";

import { t } from "@/lib/i18n";
import { COLUMNS, MSG } from "./DepartmentsPanel.messages";

interface EditDraft {
  name: string;
  domain: string;
  display_order: string;
  enabled: boolean;
}

export function DepartmentsPanel() {
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [newDept, setNewDept] = useState<CreateDepartmentBody>({ slug: "", name: "", domain: "" });
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<EditDraft>({ name: "", domain: "", display_order: "", enabled: true });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const deptQ = useQuery({ queryKey: ["admin", "departments"], queryFn: () => adminApi.adminListDepartments() });
  const domainsQ = useQuery({ queryKey: ["admin", "domains"], queryFn: () => adminApi.adminListDomains() });

  const done = (message: string) => {
    setSaved(message);
    setError("");
    qc.invalidateQueries({ queryKey: ["admin", "departments"] });
  };

  const create = useMutation({
    mutationFn: (body: CreateDepartmentBody) => adminApi.createDepartment(body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => {
      setNewDept({ slug: "", name: "", domain: "" });
      setCreateOpen(false);
      done(t(MSG.added));
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.addError))),
  });

  const update = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: UpdateDepartmentBody }) =>
      adminApi.updateDepartment(slug, body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => { setEditing(null); done(t(MSG.updated)); },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.updateError))),
  });

  const openEdit = (d: Department) => {
    setEditing(d.slug);
    setDraft({ name: d.name, domain: d.domain, display_order: String(d.display_order ?? ""), enabled: d.enabled });
    setError("");
    setSaved("");
  };

  const saveEdit = (d: Department) => {
    const body: UpdateDepartmentBody = {};
    if (draft.name.trim() && draft.name !== d.name) body.name = draft.name.trim();
    if (draft.domain && draft.domain !== d.domain) body.domain = draft.domain;
    const order = Number(draft.display_order);
    if (draft.display_order !== "" && !Number.isNaN(order) && order !== d.display_order) body.display_order = order;
    if (draft.enabled !== d.enabled) body.enabled = draft.enabled;
    if (Object.keys(body).length === 0) {
      setError(t(MSG.noChange));
      return;
    }
    update.mutate({ slug: d.slug, body });
  };

  const departments = deptQ.data ?? [];
  const domains = domainsQ.data ?? [];

  if (deptQ.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (deptQ.isError) return <ErrorNote message={adminErrorMessage(deptQ.error, t(MSG.loadError))} />;

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-departments-heading">
      <h2 id="admin-departments-heading" className="text-base font-semibold text-ink">
        {t(MSG.heading, { count: departments.length })}
      </h2>

      <Disclosure
        id="admin-departments-create"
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
                slug: newDept.slug.trim(),
                name: newDept.name.trim(),
                domain: newDept.domain || undefined,
              });
            }}
          >
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label={t(MSG.colSlug)} id="new-dept-slug" hint={t(MSG.slugHint)}>
                <TextInput
                  id="new-dept-slug"
                  value={newDept.slug}
                  onChange={(e) => setNewDept((f) => ({ ...f, slug: e.target.value }))}
                  required
                />
              </Field>
              <Field label={t(MSG.nameLabel)} id="new-dept-name">
                <TextInput
                  id="new-dept-name"
                  value={newDept.name}
                  onChange={(e) => setNewDept((f) => ({ ...f, name: e.target.value }))}
                  required
                />
              </Field>
              <Field label={t(MSG.colDomain)} id="new-dept-domain" hint={t(MSG.domainHint)}>
                <SelectInput
                  id="new-dept-domain"
                  value={newDept.domain ?? ""}
                  onChange={(e) => setNewDept((f) => ({ ...f, domain: e.target.value }))}
                >
                  {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- default domain slug (code value), not copy */}
                  <option value="">general</option>
                  {domains.map((d) => (
                    <option key={d.slug} value={d.slug}>{d.name} ({d.slug})</option>
                  ))}
                </SelectInput>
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

      {departments.length === 0 ? (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      ) : (
        <AdminTable caption={t(MSG.caption)} columns={COLUMNS.map((c) => (c ? t(c) : ""))} minWidth="52rem">
          {departments.map((d) => (
            <tr key={d.slug} className="border-t border-line-soft align-top">
              <td className="px-4 py-2.5 font-mono text-xs text-ink">{d.slug}</td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <TextInput
                    aria-label={t(MSG.nameOf, { slug: d.slug })}
                    value={draft.name}
                    onChange={(e) => setDraft((f) => ({ ...f, name: e.target.value }))}
                  />
                ) : (
                  <span className="text-ink" data-i18n="user-content">{d.name}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <SelectInput
                    aria-label={t(MSG.domainOf, { slug: d.slug })}
                    value={draft.domain}
                    onChange={(e) => setDraft((f) => ({ ...f, domain: e.target.value }))}
                  >
                    <option value={d.domain}>{d.domain}</option>
                    {domains.filter((x) => x.slug !== d.domain).map((x) => (
                      <option key={x.slug} value={x.slug}>{x.slug}</option>
                    ))}
                  </SelectInput>
                ) : (
                  <span className="text-muted">{d.domain}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <TextInput
                    aria-label={t(MSG.orderOf, { slug: d.slug })}
                    type="number"
                    className="w-24"
                    value={draft.display_order}
                    onChange={(e) => setDraft((f) => ({ ...f, display_order: e.target.value }))}
                  />
                ) : (
                  <span className="text-muted">{d.display_order}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <label className="flex items-center gap-2 text-sm text-ink">
                    <input
                      type="checkbox"
                      aria-label={t(MSG.enabledOf, { slug: d.slug })}
                      checked={draft.enabled}
                      onChange={(e) => setDraft((f) => ({ ...f, enabled: e.target.checked }))}
                      className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
                    />
                    {t(MSG.active)}
                  </label>
                ) : (
                  <Badge className={d.enabled ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
                    {d.enabled ? t(MSG.active) : t(MSG.inactive)}
                  </Badge>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <div className="flex gap-2">
                    <Button type="button" disabled={update.isPending} onClick={() => saveEdit(d)}>
                      {update.isPending ? t(MSG.saving) : t(MSG.save)}
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t(MSG.cancel)}</Button>
                  </div>
                ) : (
                  <Button type="button" variant="ghost" onClick={() => openEdit(d)}>{t(MSG.edit)}</Button>
                )}
              </td>
            </tr>
          ))}
        </AdminTable>
      )}
    </section>
  );
}
