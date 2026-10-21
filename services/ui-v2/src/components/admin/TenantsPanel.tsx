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

const COLUMNS = ["Mã (slug)", "Tên hiển thị", "Nhãn phụ", "Chuỗi cha", "Múi giờ", "Trạng thái", ""];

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
      done("Đã thêm chuỗi.");
    },
    onError: (e) => setError(adminErrorMessage(e, "Không thêm được chuỗi.")),
  });

  const update = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: UpdateTenantBody }) => adminApi.updateTenant(slug, body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => { setEditing(null); done("Đã cập nhật chuỗi."); },
    onError: (e) => setError(adminErrorMessage(e, "Không cập nhật được chuỗi.")),
  });

  const openEdit = (t: TenantMeta) => {
    setEditing(t.slug);
    setDraft({
      display_name: t.display_name, sub_label: t.sub_label, brand_color: t.brand_color, status: t.status || "active",
      parent_slug: t.parent_slug ?? "",
    });
    setError("");
    setSaved("");
  };

  const saveEdit = (t: TenantMeta) => {
    const body: UpdateTenantBody = {};
    if (draft.display_name.trim() && draft.display_name !== t.display_name) body.display_name = draft.display_name.trim();
    if (draft.sub_label !== t.sub_label) body.sub_label = draft.sub_label;
    if (draft.brand_color !== t.brand_color) body.brand_color = draft.brand_color;
    if (draft.status !== t.status) body.status = draft.status;
    if (draft.parent_slug !== (t.parent_slug ?? "")) body.parent_slug = draft.parent_slug;
    if (Object.keys(body).length === 0) {
      setError("Chưa có thay đổi nào để lưu.");
      return;
    }
    update.mutate({ slug: t.slug, body });
  };

  const tenants = tenantsQ.data ?? [];

  if (tenantsQ.isLoading) return <Spinner label="Đang tải danh sách chuỗi…" />;
  if (tenantsQ.isError) {
    return <ErrorNote message={adminErrorMessage(tenantsQ.error, "Không tải được danh sách chuỗi.")} />;
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-tenants-heading">
      <h2 id="admin-tenants-heading" className="text-base font-semibold text-ink">Chuỗi ({tenants.length})</h2>
      <p className="text-sm text-muted">
        Danh sách này là metadata, <strong>không</strong> phải ranh giới bảo mật: quyền truy cập dữ liệu của một
        chuỗi vẫn do định danh đã xác thực quyết định. Không xoá được chuỗi — chuyển trạng thái sang “Đã tắt”.
      </p>

      <Disclosure
        id="admin-tenants-create"
        open={createOpen}
        onToggle={() => setCreateOpen((v) => !v)}
        openLabel="+ Thêm chuỗi"
        closeLabel="Đóng form thêm chuỗi"
      >
        <Card>
          <form
            className="flex flex-col gap-4"
            aria-label="Thêm chuỗi"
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
              <Field label="Mã (slug)" id="new-tenant-slug" hint="Chữ thường, số, gạch dưới.">
                <TextInput
                  id="new-tenant-slug"
                  value={newTenant.slug}
                  onChange={(e) => setNewTenant((f) => ({ ...f, slug: e.target.value }))}
                  required
                />
              </Field>
              <Field label="Tên hiển thị" id="new-tenant-name">
                <TextInput
                  id="new-tenant-name"
                  value={newTenant.display_name}
                  onChange={(e) => setNewTenant((f) => ({ ...f, display_name: e.target.value }))}
                  required
                />
              </Field>
              <Field label="Nhãn phụ" id="new-tenant-sub" hint="Ví dụ: FRT · FPT Shop.">
                <TextInput
                  id="new-tenant-sub"
                  value={newTenant.sub_label ?? ""}
                  onChange={(e) => setNewTenant((f) => ({ ...f, sub_label: e.target.value }))}
                />
              </Field>
            </div>
            <div>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? "Đang thêm…" : "Thêm chuỗi"}
              </Button>
            </div>
          </form>
        </Card>
      </Disclosure>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {tenants.length === 0 ? (
        <EmptyState title="Chưa có chuỗi nào" hint="Thêm chuỗi để gán người dùng và lĩnh vực theo chuỗi." />
      ) : (
        <AdminTable caption="Chuỗi: mã, tên hiển thị, nhãn phụ, chuỗi cha, múi giờ, trạng thái" columns={COLUMNS} minWidth="64rem">
          {tenants.map((t) => (
            <tr key={t.slug} className="border-t border-line-soft align-top">
              <td className="px-4 py-2.5 font-mono text-xs text-ink">{t.slug}</td>
              <td className="px-4 py-2.5">
                {editing === t.slug ? (
                  <TextInput
                    aria-label={`Tên hiển thị của ${t.slug}`}
                    value={draft.display_name}
                    onChange={(e) => setDraft((f) => ({ ...f, display_name: e.target.value }))}
                  />
                ) : (
                  <span className="text-ink">{t.display_name || "—"}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === t.slug ? (
                  <TextInput
                    aria-label={`Nhãn phụ của ${t.slug}`}
                    value={draft.sub_label}
                    onChange={(e) => setDraft((f) => ({ ...f, sub_label: e.target.value }))}
                  />
                ) : (
                  <span className="text-muted">{t.sub_label || "—"}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === t.slug ? (
                  <SelectInput
                    aria-label={`Chuỗi cha của ${t.slug}`}
                    value={draft.parent_slug}
                    onChange={(e) => setDraft((f) => ({ ...f, parent_slug: e.target.value }))}
                  >
                    <option value="">Không có</option>
                    {tenants.filter((o) => o.slug !== t.slug).map((o) => (
                      <option key={o.slug} value={o.slug}>{o.slug}</option>
                    ))}
                  </SelectInput>
                ) : (
                  <span className="font-mono text-xs text-muted">{t.parent_slug || "—"}</span>
                )}
              </td>
              <td className="px-4 py-2.5 text-muted">{t.timezone || "—"}</td>
              <td className="px-4 py-2.5">
                {editing === t.slug ? (
                  <SelectInput
                    aria-label={`Trạng thái của ${t.slug}`}
                    value={draft.status}
                    onChange={(e) => setDraft((f) => ({ ...f, status: e.target.value }))}
                  >
                    <option value="active">Đang dùng</option>
                    <option value="inactive">Đã tắt</option>
                  </SelectInput>
                ) : (
                  <Badge className={t.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
                    {statusLabel(t.status)}
                  </Badge>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === t.slug ? (
                  <div className="flex gap-2">
                    <Button type="button" disabled={update.isPending} onClick={() => saveEdit(t)}>
                      {update.isPending ? "Đang lưu…" : "Lưu"}
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => setEditing(null)}>Huỷ</Button>
                  </div>
                ) : (
                  <Button type="button" variant="ghost" onClick={() => openEdit(t)}>Sửa</Button>
                )}
              </td>
            </tr>
          ))}
        </AdminTable>
      )}
    </section>
  );
}
