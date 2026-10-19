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
import { UserCreateForm } from "@/components/admin/UserCreateForm";

const COLUMNS = ["Người dùng", "Chuỗi / phòng ban", "Vai trò", "Trạng thái", ""];

export function UsersPanel() {
  const qc = useQueryClient();
  const [draftSearch, setDraftSearch] = useState("");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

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
    onSuccess: () => { note("Đã cập nhật vai trò."); refresh(); },
    onError: (e) => fail(e, "Không cập nhật được vai trò."),
  });
  const setEnabled = useMutation({
    mutationFn: ({ userId, enabled }: { userId: string; enabled: boolean }) => adminApi.setUserEnabled(userId, enabled),
    onSuccess: (_d, vars) => { note(vars.enabled ? "Đã mở lại tài khoản." : "Đã vô hiệu hoá tài khoản."); refresh(); },
    onError: (e) => fail(e, "Không đổi được trạng thái tài khoản."),
  });

  const toggleRole = (user: AdminUser, role: string, checked: boolean) => {
    const current = user.roles ?? [];
    const next = checked ? [...current, role] : current.filter((r) => r !== role);
    setRoles.mutate({ userId: user.id, roles: next });
  };

  const users = usersQ.data ?? [];
  const roles = rolesQ.data ?? [];

  if (usersQ.isLoading) return <Spinner label="Đang tải danh sách người dùng…" />;
  if (usersQ.isError) {
    const unavailable = adminErrorCode(usersQ.error) === "KEYCLOAK_UNAVAILABLE";
    return (
      <ErrorNote
        message={
          unavailable
            ? "Không kết nối được dịch vụ định danh (Keycloak) nên chưa tải được người dùng. Đây là lỗi hạ tầng, không phải danh sách trống — thử lại sau hoặc liên hệ quản trị hệ thống."
            : adminErrorMessage(usersQ.error, "Không tải được danh sách người dùng.")
        }
      />
    );
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-users-heading">
      <h2 id="admin-users-heading" className="sr-only">Danh sách người dùng</h2>

      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => { e.preventDefault(); setSearch(draftSearch.trim()); }}
      >
        <Field label="Tìm người dùng" id="admin-users-search" hint="Tìm theo tên đăng nhập, họ tên hoặc email.">
          <TextInput
            id="admin-users-search"
            value={draftSearch}
            onChange={(e) => setDraftSearch(e.target.value)}
            placeholder="vd: finance.lead"
          />
        </Field>
        <Button type="submit" variant="ghost">Tìm</Button>
        {search && (
          <Button type="button" variant="ghost" onClick={() => { setDraftSearch(""); setSearch(""); }}>
            Bỏ lọc
          </Button>
        )}
      </form>

      <Disclosure
        id="admin-users-create"
        open={createOpen}
        onToggle={() => setCreateOpen((v) => !v)}
        openLabel="+ Thêm người dùng"
        closeLabel="Đóng form thêm người dùng"
      >
        <UserCreateForm
          roles={roles}
          onCreated={() => { setCreateOpen(false); note("Đã tạo người dùng."); refresh(); }}
        />
      </Disclosure>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {users.length === 0 ? (
        <EmptyState
          title="Không có người dùng nào khớp"
          hint="Thử bỏ lọc tìm kiếm, hoặc thêm người dùng mới."
        />
      ) : (
        <AdminTable caption="Người dùng realm: chuỗi, phòng ban, vai trò, trạng thái" columns={COLUMNS} minWidth="56rem">
          {users.map((u) => (
            <Fragment key={u.id}>
              <tr className="border-t border-line-soft align-top">
                <td className="px-4 py-2.5">
                  <div className="font-medium text-ink">{u.username || "—"}</div>
                  <div className="text-xs text-muted">{u.name || "—"}</div>
                  <div className="text-xs text-muted">{u.email || "—"}</div>
                </td>
                <td className="px-4 py-2.5 text-muted">
                  <div>{u.chain || "—"}</div>
                  <div className="text-xs">{u.department || "—"}</div>
                </td>
                <td className="px-4 py-2.5 text-ink">
                  {u.roles.length > 0 ? u.roles.join(", ") : <span className="text-muted">Chưa gán</span>}
                </td>
                <td className="px-4 py-2.5">
                  <Badge className={u.enabled ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
                    {u.enabled ? "Đang hoạt động" : "Đã vô hiệu hoá"}
                  </Badge>
                </td>
                <td className="px-4 py-2.5">
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      aria-expanded={expanded === u.id}
                      aria-controls={`admin-user-roles-${u.id}`}
                      onClick={() => setExpanded((v) => (v === u.id ? null : u.id))}
                    >
                      {expanded === u.id ? "Đóng" : "Sửa vai trò"}
                    </Button>
                    <Button
                      type="button"
                      variant={u.enabled ? "danger" : "ghost"}
                      disabled={setEnabled.isPending}
                      onClick={() => setEnabled.mutate({ userId: u.id, enabled: !u.enabled })}
                    >
                      {u.enabled ? "Vô hiệu hoá" : "Mở lại"}
                    </Button>
                  </div>
                </td>
              </tr>
              {expanded === u.id && (
                <tr className="border-t border-line-soft bg-card-2">
                  <td colSpan={COLUMNS.length} className="px-4 py-3" id={`admin-user-roles-${u.id}`}>
                    <RolePicker
                      idPrefix={`admin-user-${u.id}`}
                      legend={`Vai trò của ${u.username || u.id}`}
                      roles={roles}
                      selected={u.roles}
                      disabled={setRoles.isPending}
                      onToggle={(role, checked) => toggleRole(u, role, checked)}
                    />
                    <p className="mt-2 text-xs text-muted">
                      Mỗi lần tích/bỏ tích sẽ lưu ngay. Không thể tự bỏ vai trò platform.admin của chính mình.
                    </p>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </AdminTable>
      )}
    </section>
  );
}
