/**
 * Màn "Quyền theo vai trò" — ma trận RBAC (permission → tập vai trò được phép).
 *
 * Mỗi dòng là một permission mà backend thật sự kiểm (`require_permission`).
 * `source` cho biết dòng đang là mặc định code hay đã bị admin ghi đè; backend
 * giữ `platform.admin` làm **sàn không thể xoá** trên các permission lớp admin
 * và từ chối (422) nếu một lần lưu làm mất sàn đó — nên FE không tự suy luận
 * cấm/cho, chỉ hiện lại thông điệp của backend.
 *
 * Dòng `open_to_all` là mở cho mọi vai trò theo code ⇒ chỉ đọc (không có gì để
 * ghi đè), hiện rõ như vậy thay vì bày một bộ chọn không có tác dụng.
 */
import { Fragment, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage, sourceLabel, type RbacPermission } from "@/lib/adminApi";
import { Badge, Button, ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { RolePicker } from "@/components/admin/RolePicker";
import { RoleCodeToggle, RoleNames } from "@/components/admin/RoleName";
import { PermissionName, permissionName } from "@/components/admin/PermissionName";
import { t, tNode } from "@/lib/i18n";
import { RBAC_MSG as M } from "@/components/admin/usersRbac.messages";

const COLUMN_COUNT = 4;
const columns = () => [t(M.colPermission), t(M.colRoles), t(M.colSource), ""];

export function RbacMatrixPanel() {
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState<string | null>(null);
  const [draft, setDraft] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const permsQ = useQuery({ queryKey: ["admin", "rbac-permissions"], queryFn: () => adminApi.listRbacPermissions() });
  const rolesQ = useQuery({
    queryKey: ["admin", "roles"],
    queryFn: () => adminApi.listRoles(),
    staleTime: 5 * 60 * 1000,
  });

  const save = useMutation({
    mutationFn: ({ key, roles }: { key: string; roles: string[] }) => adminApi.setRbacPermission(key, roles),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (updated) => {
      setSaved(t(M.saved, { name: permissionName(updated.permission_key, updated.label), version: updated.version }));
      setExpanded(null);
      qc.invalidateQueries({ queryKey: ["admin", "rbac-permissions"] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(M.saveFailed))),
  });

  const open = (perm: RbacPermission) => {
    setExpanded(perm.permission_key);
    setDraft([...perm.roles]);
    setError("");
    setSaved("");
  };

  const roles = rolesQ.data ?? [];
  const perms = permsQ.data ?? [];

  if (permsQ.isLoading) return <Spinner label={t(M.loading)} />;
  if (permsQ.isError) {
    return <ErrorNote message={adminErrorMessage(permsQ.error, t(M.loadFailed))} />;
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-rbac-heading">
      <h2 id="admin-rbac-heading" className="text-base font-semibold text-ink">
        {t(M.heading, { n: perms.length })}
      </h2>
      <p className="text-sm text-muted">
        {tNode(M.intro, { b: (chunks) => <strong>{chunks}</strong> })}
      </p>
      <div><RoleCodeToggle /></div>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      <AdminTable caption={t(M.caption)} columns={columns()} minWidth="56rem">
        {perms.map((p) => {
          const editing = expanded === p.permission_key;
          return (
            <Fragment key={p.permission_key}>
              <tr className="border-t border-line-soft align-top">
                <td className="px-4 py-2.5">
                  <PermissionName permKey={p.permission_key} label={p.label} />
                </td>
                <td className="px-4 py-2.5 text-ink">
                  {p.open_to_all ? (
                    <span className="text-muted">{t(M.allSignedIn)}</span>
                  ) : (
                    <RoleNames roles={p.roles} empty={<span className="text-muted">{t(M.noRoles)}</span>} />
                  )}
                </td>
                <td className="px-4 py-2.5">
                  <Badge className={p.source === "db" ? "bg-status-info-bg text-status-info" : "bg-card-2 text-muted"}>
                    {sourceLabel(p.source)}
                  </Badge>
                  {p.admin_floor && <div className="mt-1 text-xs text-muted">{t(M.adminFloor)}</div>}
                </td>
                <td className="px-4 py-2.5">
                  {p.open_to_all ? (
                    <span className="text-xs text-muted">{t(M.readOnly)}</span>
                  ) : (
                    <Button
                      type="button"
                      variant="ghost"
                      aria-expanded={editing}
                      aria-controls={`admin-rbac-${p.permission_key}`}
                      onClick={() => (editing ? setExpanded(null) : open(p))}
                    >
                      {t(editing ? M.close : M.edit)}
                    </Button>
                  )}
                </td>
              </tr>
              {editing && (
                <tr className="border-t border-line-soft bg-card-2">
                  <td colSpan={COLUMN_COUNT} className="px-4 py-3" id={`admin-rbac-${p.permission_key}`}>
                    <RolePicker
                      idPrefix={`admin-rbac-${p.permission_key}`}
                      legend={t(M.legend, { name: permissionName(p.permission_key, p.label) })}
                      roles={roles}
                      selected={draft}
                      disabled={save.isPending}
                      onToggle={(role, checked) =>
                        setDraft((d) => (checked ? [...d, role] : d.filter((r) => r !== role)))
                      }
                    />
                    <p className="mt-2 text-xs text-muted">
                      {tNode(M.defaults, { roles: <RoleNames roles={p.default_roles} /> })}
                    </p>
                    <div className="mt-3 flex items-center gap-3">
                      <Button
                        type="button"
                        disabled={save.isPending || draft.length === 0}
                        onClick={() => save.mutate({ key: p.permission_key, roles: draft })}
                      >
                        {t(save.isPending ? M.saving : M.save)}
                      </Button>
                      <button
                        type="button"
                        onClick={() => setDraft([...p.default_roles])}
                        className="text-sm font-semibold text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        {t(M.reset)}
                      </button>
                    </div>
                    {draft.length === 0 && (
                      <p className="mt-2 text-sm text-status-err" role="alert">
                        {t(M.emptyError)}
                      </p>
                    )}
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </AdminTable>
    </section>
  );
}
