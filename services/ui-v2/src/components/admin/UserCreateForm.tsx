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
    onError: (e) => setError(adminErrorMessage(e, "Không tạo được người dùng.")),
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
      <form onSubmit={submit} className="flex flex-col gap-4" aria-label="Tạo người dùng mới">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tên đăng nhập" id="new-user-username">
            <TextInput
              id="new-user-username"
              value={form.username}
              onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
              required
            />
          </Field>
          <Field label="Email" id="new-user-email" hint="Realm nội bộ chấp nhận địa chỉ không có TLD (vd user@local).">
            <TextInput
              id="new-user-email"
              type="email"
              value={form.email}
              onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              required
            />
          </Field>
          <Field label="Họ tên" id="new-user-name">
            <TextInput
              id="new-user-name"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </Field>
          <Field label="Chuỗi (tenant)" id="new-user-chain">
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
            label="Mật khẩu tạm"
            id="new-user-password"
            hint="Để trống thì hệ thống tự sinh. Người dùng buộc phải đổi khi đăng nhập lần đầu."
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
          legend="Vai trò"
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
          <ErrorNote message="Không tải được danh sách chuỗi (tenant) — chưa tạo được người dùng." />
        )}
        {error && <ErrorNote message={error} />}

        <div>
          <Button type="submit" disabled={create.isPending || chains.length === 0}>
            {create.isPending ? "Đang tạo…" : "Tạo người dùng"}
          </Button>
        </div>
      </form>
    </Card>
  );
}
