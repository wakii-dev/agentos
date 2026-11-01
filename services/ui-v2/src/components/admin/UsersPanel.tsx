/**
 * Màn "Người dùng" — danh sách realm + gán vai trò + bật/tắt tài khoản.
 *
 * Danh tính sống ở Keycloak (không có bảng `users` trong DB), nên mọi thao tác
 * đi qua `/admin/users` (proxy Admin REST API). Hai hệ quả hiện lên UI:
 *   • Tìm kiếm dùng tham số `?search=` của chính endpoint (Keycloak tìm theo
 *     username/họ tên/email) — không tải hết rồi lọc ở trình duyệt.
 *   • Keycloak hỏng ⇒ backend trả **503 KEYCLOAK_UNAVAILABLE**. Màn nói đúng
 *     điều đó thay vì hiện "danh sách trống" (fail-loud — rules §0).
 *
 * Vai trò là MULTI-role: mỗi lần tích/bỏ tích gửi **toàn bộ tập mong muốn**,
 * server tự thêm/bớt. Backend chặn tự khoá mình (`SELF_LOCKOUT`/`SELF_DISABLE`)
 * — FE hiện nguyên văn thông điệp đó.
 */
import { Fragment, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorCode, adminErrorMessage, type AdminUser } from "@/lib/adminApi";
import { Badge, Button, EmptyState, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { AdminTable, Disclosure, SavedNote } from "@/components/admin/adminUi";
import { RolePicker } from "@/components/admin/RolePicker";
import { RoleCodeToggle, RoleNames } from "@/components/admin/RoleName";
import { UserCreateForm } from "@/components/admin/UserCreateForm";
import { Modal } from "@/components/sessions/Modal";
import { t } from "@/lib/i18n";
import { USERS_MSG as M } from "@/components/admin/usersRbac.messages";

const COLUMN_COUNT = 5;
const columns = () => [t(M.colUser), t(M.colChainDept), t(M.colRoles), t(M.colStatus), ""];

export function UsersPanel() {
  const qc = useQueryClient();
  const [draftSearch, setDraftSearch] = useState("");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  // Vô hiệu hoá khoá đăng nhập của người khác ngay ⇒ phải qua hộp xác nhận (mở lại thì không cần).
  const [confirmDisable, setConfirmDisable] = useState<AdminUser | null>(null);

  const usersQ = useQuery({
    queryKey: ["admin", "users", search],
    queryFn: () => adminApi.listUsers(search || undefined),
  });
  const rolesQ = useQuery({
    queryKey: ["admin", "roles"],
    queryFn: () => adminApi.listRoles(),
    staleTime: 5 * 60 * 1000,
  });

  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "users"] });
  const note = (message: string) => { setSaved(message); setError(""); };
  const fail = (e: unknown, fallback: string) => { setError(adminErrorMessage(e, fallback)); setSaved(""); };

  const setRoles = useMutation({
    mutationFn: ({ userId, roles }: { userId: string; roles: string[] }) => adminApi.setUserRoles(userId, roles),
    onSuccess: () => { note(t(M.rolesUpdated)); refresh(); },
    onError: (e) => fail(e, t(M.rolesFailed)),
  });
  const setEnabled = useMutation({
    mutationFn: ({ userId, enabled }: { userId: string; enabled: boolean }) => adminApi.setUserEnabled(userId, enabled),
    onSuccess: (_d, vars) => { note(t(vars.enabled ? M.reEnabled : M.disabled)); refresh(); },
    onError: (e) => fail(e, t(M.statusFailed)),
  });

  const toggleRole = (user: AdminUser, role: string, checked: boolean) => {
    const current = user.roles ?? [];
    const next = checked ? [...current, role] : current.filter((r) => r !== role);
    setRoles.mutate({ userId: user.id, roles: next });
  };

  const users = usersQ.data ?? [];
  const roles = rolesQ.data ?? [];

  if (usersQ.isLoading) return <Spinner label={t(M.loading)} />;
  if (usersQ.isError) {
    const unavailable = adminErrorCode(usersQ.error) === "KEYCLOAK_UNAVAILABLE";
    return (
      <ErrorNote
        message={
          unavailable
            ? t(M.keycloakDown)
            : adminErrorMessage(usersQ.error, t(M.loadFailed))
        }
      />
    );
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-users-heading">
      <h2 id="admin-users-heading" className="sr-only">{t(M.heading)}</h2>

      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => { e.preventDefault(); setSearch(draftSearch.trim()); }}
      >
        <Field label={t(M.search)} id="admin-users-search" hint={t(M.searchHint)}>
          <TextInput
            id="admin-users-search"
            value={draftSearch}
            onChange={(e) => setDraftSearch(e.target.value)}
            placeholder={t(M.searchPlaceholder)}
          />
        </Field>
        <Button type="submit" variant="ghost">{t(M.searchSubmit)}</Button>
        {search && (
          <Button type="button" variant="ghost" onClick={() => { setDraftSearch(""); setSearch(""); }}>
            {t(M.clearFilter)}
          </Button>
        )}
        {/* Cao bằng nút "Tìm" (38px) để cùng hàng, không lệch thấp hơn. */}
        <div className="flex min-h-[38px] items-center"><RoleCodeToggle /></div>
      </form>

      <Disclosure
        id="admin-users-create"
        open={createOpen}
        onToggle={() => setCreateOpen((v) => !v)}
        openLabel={t(M.openCreate)}
        closeLabel={t(M.closeCreate)}
      >
        <UserCreateForm
          roles={roles}
          onCreated={() => { setCreateOpen(false); note(t(M.created)); refresh(); }}
        />
      </Disclosure>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {users.length === 0 ? (
        <EmptyState
          title={t(M.empty)}
          hint={t(M.emptyHint)}
        />
      ) : (
        <AdminTable caption={t(M.caption)} columns={columns()} minWidth="56rem">
          {users.map((u) => (
            <Fragment key={u.id}>
              <tr className="border-t border-line-soft align-top">
                <td className="px-4 py-2.5" data-i18n="user-content">
                  <div className="font-medium text-ink">{u.username || "—"}</div>
                  <div className="text-xs text-muted">{u.name || "—"}</div>
                  <div className="text-xs text-muted">{u.email || "—"}</div>
                </td>
                <td className="px-4 py-2.5 text-muted" data-i18n="user-content">
                  <div>{u.chain || "—"}</div>
                  <div className="text-xs">{u.department || "—"}</div>
                </td>
                <td className="px-4 py-2.5 text-ink">
                  <RoleNames roles={u.roles} empty={<span className="text-muted">{t(M.noRoles)}</span>} />
                </td>
                <td className="px-4 py-2.5">
                  <Badge className={u.enabled ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
                    {t(u.enabled ? M.active : M.inactive)}
                  </Badge>
                </td>
                <td className="px-4 py-2.5 whitespace-nowrap">
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      aria-expanded={expanded === u.id}
                      aria-controls={`admin-user-roles-${u.id}`}
                      onClick={() => setExpanded((v) => (v === u.id ? null : u.id))}
                    >
                      {t(expanded === u.id ? M.close : M.editRoles)}
                    </Button>
                    <Button
                      type="button"
                      variant={u.enabled ? "danger" : "ghost"}
                      disabled={setEnabled.isPending}
                      onClick={() => (u.enabled ? setConfirmDisable(u) : setEnabled.mutate({ userId: u.id, enabled: true }))}
                    >
                      {t(u.enabled ? M.disable : M.enable)}
                    </Button>
                  </div>
                </td>
              </tr>
              {expanded === u.id && (
                <tr className="border-t border-line-soft bg-card-2">
                  <td colSpan={COLUMN_COUNT} className="px-4 py-3" id={`admin-user-roles-${u.id}`}>
                    <RolePicker
                      idPrefix={`admin-user-${u.id}`}
                      legend={t(M.rolesOf, { user: u.username || u.id })}
                      roles={roles}
                      selected={u.roles}
                      disabled={setRoles.isPending}
                      onToggle={(role, checked) => toggleRole(u, role, checked)}
                    />
                    <p className="mt-2 text-xs text-muted">
                      {t(M.rolesNote)}
                    </p>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </AdminTable>
      )}

      <Modal
        open={confirmDisable !== null}
        onClose={() => setConfirmDisable(null)}
        title={t(M.disableTitle, { user: confirmDisable?.username || confirmDisable?.id || "" })}
        footer={
          <>
            <Button type="button" variant="ghost" onClick={() => setConfirmDisable(null)}>{t(M.disableCancel)}</Button>
            <Button
              type="button"
              variant="danger"
              disabled={setEnabled.isPending}
              onClick={() => {
                if (confirmDisable) setEnabled.mutate({ userId: confirmDisable.id, enabled: false });
                setConfirmDisable(null);
              }}
            >
              {t(M.disableConfirm)}
            </Button>
          </>
        }
      >
        <p className="text-sm text-ink">
          {t(M.disableBody, { user: confirmDisable?.username || confirmDisable?.id || "" })}
        </p>
      </Modal>
    </section>
  );
}
