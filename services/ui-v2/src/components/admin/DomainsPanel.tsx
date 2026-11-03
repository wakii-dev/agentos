/**
 * Màn "Lĩnh vực & tuân thủ" — danh mục lĩnh vực (SoT trong Postgres).
 *
 * Danh mục này là nguồn của enum lĩnh vực/vertical mà các bề mặt khác đọc, và
 * `vertical` của mỗi dòng quyết định hồ sơ NIST + policy che dữ liệu được áp.
 * Không có xoá: đổi `status` sang `inactive` để rút khỏi danh sách đang dùng.
 *
 * Nút "Quản trị tuân thủ" chọn lĩnh vực để bảng NIST/redaction (component bên
 * cạnh) làm việc trên — một lựa chọn hiển thị, không phải state bền.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage, statusLabel, type DomainMeta, type UpdateDomainBody } from "@/lib/adminApi";
import { Badge, Button, EmptyState, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { AdminTable, Disclosure, SavedNote } from "@/components/admin/adminUi";
import { DomainCreateForm } from "@/components/admin/DomainCreateForm";
import { ConfirmDialog } from "@/components/sessions/ConfirmDialog";

import { RoleCodeToggle, RoleName } from "@/components/admin/RoleName";
import { t } from "@/lib/i18n";
import { COLUMNS, MSG } from "./DomainsPanel.messages";
import { enumTitle } from "@/lib/enumLabel";

interface EditDraft {
  name: string;
  vertical: string;
}

export function DomainsPanel({
  selected, onSelect,
}: {
  selected: string | null;
  onSelect: (slug: string | null) => void;
}) {
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<EditDraft>({ name: "", vertical: "" });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  // Tắt lĩnh vực làm mọi chuỗi mất lĩnh vực đó ⇒ hộp xác nhận (Bật lại thì không cần) — #1728.
  const [confirmOff, setConfirmOff] = useState<DomainMeta | null>(null);

  const domainsQ = useQuery({ queryKey: ["admin", "domains"], queryFn: () => adminApi.adminListDomains() });

  const done = (message: string) => {
    setSaved(message);
    setError("");
    qc.invalidateQueries({ queryKey: ["admin", "domains"] });
  };

  const update = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: UpdateDomainBody }) => adminApi.updateDomain(slug, body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => { setEditing(null); done(t(MSG.updated)); },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.updateError))),
  });

  const openEdit = (d: DomainMeta) => {
    setEditing(d.slug);
    setDraft({ name: d.name, vertical: d.vertical });
    setError("");
    setSaved("");
  };

  const saveEdit = (d: DomainMeta) => {
    const body: UpdateDomainBody = {};
    if (draft.name.trim() && draft.name !== d.name) body.name = draft.name.trim();
    if (draft.vertical.trim() && draft.vertical !== d.vertical) body.vertical = draft.vertical.trim();
    if (Object.keys(body).length === 0) {
      setError(t(MSG.noChange));
      return;
    }
    update.mutate({ slug: d.slug, body });
  };

  const domains = domainsQ.data ?? [];

  if (domainsQ.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (domainsQ.isError) {
    return <ErrorNote message={adminErrorMessage(domainsQ.error, t(MSG.loadError))} />;
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-domains-heading">
      <h2 id="admin-domains-heading" className="text-base font-semibold text-ink">{t(MSG.heading, { count: domains.length })}</h2>
      <div><RoleCodeToggle /></div>

      <Disclosure
        id="admin-domains-create"
        open={createOpen}
        onToggle={() => setCreateOpen((v) => !v)}
        openLabel={t(MSG.openCreate)}
        closeLabel={t(MSG.closeCreate)}
      >
        <DomainCreateForm onCreated={() => { setCreateOpen(false); done(t(MSG.added)); }} />
      </Disclosure>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {domains.length === 0 ? (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      ) : (
        <AdminTable
          caption={t(MSG.caption)}
          columns={COLUMNS.map((c) => (c ? t(c) : ""))}
          minWidth="60rem"
        >
          {domains.map((d) => (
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
                  <TextInput
                    aria-label={t(MSG.verticalOf, { slug: d.slug })}
                    value={draft.vertical}
                    onChange={(e) => setDraft((f) => ({ ...f, vertical: e.target.value }))}
                  />
                ) : (
                  <span className="text-muted">{d.vertical}</span>
                )}
              </td>
              <td className="px-4 py-2.5 text-xs text-muted">
                <div><RoleName code={d.owner_role} /></div>
                <div><RoleName code={d.default_approver_role} /></div>
              </td>
              <td className="px-4 py-2.5">
                <Badge className={d.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"} title={enumTitle(d.status)}>
                  {statusLabel(d.status)}
                </Badge>
              </td>
              <td className="px-4 py-2.5">
                <div className="flex flex-wrap gap-2">
                  {editing === d.slug ? (
                    <>
                      <Button type="button" disabled={update.isPending} onClick={() => saveEdit(d)}>
                        {update.isPending ? t(MSG.saving) : t(MSG.save)}
                      </Button>
                      <Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t(MSG.cancel)}</Button>
                    </>
                  ) : (
                    <>
                      <Button type="button" variant="ghost" onClick={() => openEdit(d)}>{t(MSG.edit)}</Button>
                      <Button
                        type="button"
                        variant="ghost"
                        disabled={update.isPending}
                        onClick={() =>
                          d.status === "active"
                            ? setConfirmOff(d)
                            : update.mutate({ slug: d.slug, body: { status: "active" } })
                        }
                      >
                        {d.status === "active" ? t(MSG.disable) : t(MSG.enable)}
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        aria-pressed={selected === d.slug}
                        onClick={() => onSelect(selected === d.slug ? null : d.slug)}
                      >
                        {selected === d.slug ? t(MSG.viewingCompliance) : t(MSG.manageCompliance)}
                      </Button>
                    </>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </AdminTable>
      )}

      <ConfirmDialog
        open={confirmOff !== null}
        onClose={() => setConfirmOff(null)}
        title={t(MSG.disableTitle, { name: confirmOff?.name || confirmOff?.slug || "" })}
        confirmLabel={t(MSG.disableConfirm)}
        pending={update.isPending}
        onConfirm={() => {
          if (confirmOff) update.mutate({ slug: confirmOff.slug, body: { status: "inactive" } });
        }}
      >
        {t(MSG.disableBody, { name: confirmOff?.name || confirmOff?.slug || "" })}
      </ConfirmDialog>
    </section>
  );
}
