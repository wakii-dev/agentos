/**
 * Form tạo người dùng realm (`POST /admin/users`).
 *
 * Danh sách chuỗi (tenant) lấy từ registry DB (`GET /tenants`) và **bỏ `frt`** —
 * khớp đúng `_allowed_chains()` của backend (hub `frt` không phải chain của một
 * người dùng). Vai trò lấy từ danh mục đóng `GET /admin/roles`.
 *
 * Mật khẩu tạm để trống ⇒ backend tự sinh (và luôn đặt cờ "phải đổi khi đăng
 * nhập lần đầu"). FE không bao giờ hiện lại mật khẩu đã sinh.
 */
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { adminApi, adminErrorMessage, type CreateUserBody } from "@/lib/adminApi";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { RolePicker } from "@/components/admin/RolePicker";
import { t } from "@/lib/i18n";
import { USERS_MSG as M } from "@/components/admin/usersRbac.messages";

interface CreateForm {
  username: string;
  email: string;
  name: string;
  chain: string;
  roles: string[];
  temporary_password: string;
}

const EMPTY: CreateForm = { username: "", email: "", name: "", chain: "", roles: [], temporary_password: "" };

export function UserCreateForm({ roles, onCreated }: { roles: string[]; onCreated: () => void }) {
  const [form, setForm] = useState<CreateForm>(EMPTY);
  const [error, setError] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants", "picker"], queryFn: () => adminApi.listTenants() });
  const chains = (tenantsQ.data ?? []).filter((t) => t.slug !== "frt");

  const create = useMutation({
    mutationFn: (body: CreateUserBody) => adminApi.createUser(body),
    onMutate: () => setError(""),
    onSuccess: () => {
      setForm(EMPTY);
      onCreated();
    },
    onError: (e) => setError(adminErrorMessage(e, t(M.createFailed))),
  });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    create.mutate({
      username: form.username.trim(),
      email: form.email.trim(),
      name: form.name.trim() || undefined,
      chain: form.chain || chains[0]?.slug || "",
      roles: form.roles,
      temporary_password: form.temporary_password.trim() || undefined,
    });
  };

  return (
    <Card>
      <form onSubmit={submit} className="flex flex-col gap-4" aria-label={t(M.createForm)}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t(M.username)} id="new-user-username">
            <TextInput
              id="new-user-username"
              value={form.username}
              onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
              required
            />
          </Field>
          <Field label={t(M.email)} id="new-user-email" hint={t(M.emailHint)}>
            <TextInput
              id="new-user-email"
              type="email"
              value={form.email}
              onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              required
            />
          </Field>
          <Field label={t(M.name)} id="new-user-name">
            <TextInput
              id="new-user-name"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </Field>
          <Field label={t(M.chain)} id="new-user-chain">
            <SelectInput
              id="new-user-chain"
              value={form.chain || chains[0]?.slug || ""}
              onChange={(e) => setForm((f) => ({ ...f, chain: e.target.value }))}
            >
              {chains.map((t) => (
                <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
              ))}
            </SelectInput>
          </Field>
          <Field
            label={t(M.password)}
            id="new-user-password"
            hint={t(M.passwordHint)}
          >
            <TextInput
              id="new-user-password"
              type="password"
              autoComplete="new-password"
              value={form.temporary_password}
              onChange={(e) => setForm((f) => ({ ...f, temporary_password: e.target.value }))}
            />
          </Field>
        </div>

        <RolePicker
          idPrefix="new-user-role"
          legend={t(M.rolesLegend)}
          roles={roles}
          selected={form.roles}
          onToggle={(role, checked) =>
            setForm((f) => ({
              ...f,
              roles: checked ? [...f.roles, role] : f.roles.filter((r) => r !== role),
            }))
          }
        />

        {chains.length === 0 && !tenantsQ.isLoading && (
          <ErrorNote message={t(M.chainsFailed)} />
        )}
        {error && <ErrorNote message={error} />}

        <div>
          <Button type="submit" disabled={create.isPending || chains.length === 0}>
            {t(create.isPending ? M.creating : M.create)}
          </Button>
        </div>
      </form>
    </Card>
  );
}
