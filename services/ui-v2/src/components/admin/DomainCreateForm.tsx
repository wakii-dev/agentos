/**
 * Form tạo lĩnh vực (`POST /admin/domains`).
 *
 * `vertical` quyết định hồ sơ NIST và policy che dữ liệu mà lĩnh vực này chịu
 * (backend resolve qua cột `vertical`), nên để trống sẽ thành `general` — nói rõ
 * trong hint thay vì để người dùng đoán.
 *
 * Vai trò chủ sở hữu / vai trò duyệt mặc định chọn từ danh mục vai trò đóng
 * (`GET /admin/roles`) — gõ tay một vai trò không tồn tại là cách tạo cấu hình
 * chết (không ai khớp), nên dùng select.
 */
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { adminApi, adminErrorMessage, type CreateDomainBody } from "@/lib/adminApi";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { t } from "@/lib/i18n";
import { roleOptionText, useShowRoleCodes } from "@/lib/roleLabels";
import { MSG } from "./DomainsPanel.messages";

/** Vai trò mặc định phía server khi để trống owner/approver. */
const DEFAULT_ROLE = "platform.admin";
const EMPTY: CreateDomainBody = { slug: "", name: "", vertical: "", owner_role: "", default_approver_role: "" };

export function DomainCreateForm({ onCreated }: { onCreated: () => void }) {
  const [form, setForm] = useState<CreateDomainBody>(EMPTY);
  const [error, setError] = useState("");
  const [showCodes] = useShowRoleCodes();

  const rolesQ = useQuery({
    queryKey: ["admin", "roles"],
    queryFn: () => adminApi.listRoles(),
    staleTime: 5 * 60 * 1000,
  });
  const roles = rolesQ.data ?? [];

  const create = useMutation({
    mutationFn: (body: CreateDomainBody) => adminApi.createDomain(body),
    onMutate: () => setError(""),
    onSuccess: () => { setForm(EMPTY); onCreated(); },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.createAddError))),
  });

  return (
    <Card>
      <form
        className="flex flex-col gap-4"
        aria-label={t(MSG.createForm)}
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate({
            slug: form.slug.trim(),
            name: form.name.trim(),
            vertical: form.vertical?.trim() || undefined,
            owner_role: form.owner_role || undefined,
            default_approver_role: form.default_approver_role || undefined,
          });
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t(MSG.colSlug)} id="new-domain-slug" hint={t(MSG.createSlugHint)}>
            <TextInput
              id="new-domain-slug"
              value={form.slug}
              onChange={(e) => setForm((f) => ({ ...f, slug: e.target.value }))}
              required
            />
          </Field>
          <Field label={t(MSG.createName)} id="new-domain-name">
            <TextInput
              id="new-domain-name"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              required
            />
          </Field>
          <Field
            label={t(MSG.createVertical)}
            id="new-domain-vertical"
            hint={t(MSG.createVerticalHint)}
          >
            <TextInput
              id="new-domain-vertical"
              value={form.vertical ?? ""}
              onChange={(e) => setForm((f) => ({ ...f, vertical: e.target.value }))}
            />
          </Field>
          <Field label={t(MSG.createOwner)} id="new-domain-owner" hint={t(MSG.createRoleHint)}>
            <SelectInput
              id="new-domain-owner"
              value={form.owner_role ?? ""}
              onChange={(e) => setForm((f) => ({ ...f, owner_role: e.target.value }))}
            >
              <option value="" title={DEFAULT_ROLE}>{roleOptionText(DEFAULT_ROLE, showCodes)}</option>
              {roles.map((r) => <option key={r} value={r} title={r}>{roleOptionText(r, showCodes)}</option>)}
            </SelectInput>
          </Field>
          <Field label={t(MSG.createApprover)} id="new-domain-approver" hint={t(MSG.createRoleHint)}>
            <SelectInput
              id="new-domain-approver"
              value={form.default_approver_role ?? ""}
              onChange={(e) => setForm((f) => ({ ...f, default_approver_role: e.target.value }))}
            >
              <option value="" title={DEFAULT_ROLE}>{roleOptionText(DEFAULT_ROLE, showCodes)}</option>
              {roles.map((r) => <option key={r} value={r} title={r}>{roleOptionText(r, showCodes)}</option>)}
            </SelectInput>
          </Field>
        </div>

        {error && <ErrorNote message={error} />}

        <div>
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? t(MSG.createAdding) : t(MSG.createForm)}
          </Button>
        </div>
      </form>
    </Card>
  );
}
