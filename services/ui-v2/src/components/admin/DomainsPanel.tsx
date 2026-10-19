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

const COLUMNS = ["Mã (slug)", "Tên", "Nhóm nghiệp vụ", "Vai trò chủ sở hữu / duyệt", "Trạng thái", ""];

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

  const domainsQ = useQuery({ queryKey: ["admin", "domains"], queryFn: () => adminApi.adminListDomains() });

  const done = (message: string) => {
    setSaved(message);
    setError("");
    qc.invalidateQueries({ queryKey: ["admin", "domains"] });
  };

  const update = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: UpdateDomainBody }) => adminApi.updateDomain(slug, body),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => { setEditing(null); done("Đã cập nhật lĩnh vực."); },
    onError: (e) => setError(adminErrorMessage(e, "Không cập nhật được lĩnh vực.")),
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
      setError("Chưa có thay đổi nào để lưu.");
      return;
    }
    update.mutate({ slug: d.slug, body });
  };

  const domains = domainsQ.data ?? [];

  if (domainsQ.isLoading) return <Spinner label="Đang tải danh mục lĩnh vực…" />;
  if (domainsQ.isError) {
    return <ErrorNote message={adminErrorMessage(domainsQ.error, "Không tải được danh mục lĩnh vực.")} />;
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-domains-heading">
      <h2 id="admin-domains-heading" className="text-base font-semibold text-ink">Lĩnh vực ({domains.length})</h2>

      <Disclosure
        id="admin-domains-create"
        open={createOpen}
        onToggle={() => setCreateOpen((v) => !v)}
        openLabel="+ Thêm lĩnh vực"
        closeLabel="Đóng form thêm lĩnh vực"
      >
        <DomainCreateForm onCreated={() => { setCreateOpen(false); done("Đã thêm lĩnh vực."); }} />
      </Disclosure>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {domains.length === 0 ? (
        <EmptyState title="Chưa có lĩnh vực nào" hint="Thêm lĩnh vực để gán quy trình, phòng ban và hồ sơ tuân thủ." />
      ) : (
        <AdminTable
          caption="Lĩnh vực: mã, tên, nhóm nghiệp vụ, vai trò, trạng thái"
          columns={COLUMNS}
          minWidth="60rem"
        >
          {domains.map((d) => (
            <tr key={d.slug} className="border-t border-line-soft align-top">
              <td className="px-4 py-2.5 font-mono text-xs text-ink">{d.slug}</td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <TextInput
                    aria-label={`Tên lĩnh vực ${d.slug}`}
                    value={draft.name}
                    onChange={(e) => setDraft((f) => ({ ...f, name: e.target.value }))}
                  />
                ) : (
                  <span className="text-ink">{d.name}</span>
                )}
              </td>
              <td className="px-4 py-2.5">
                {editing === d.slug ? (
                  <TextInput
                    aria-label={`Nhóm nghiệp vụ của ${d.slug}`}
                    value={draft.vertical}
                    onChange={(e) => setDraft((f) => ({ ...f, vertical: e.target.value }))}
                  />
                ) : (
                  <span className="text-muted">{d.vertical}</span>
                )}
              </td>
              <td className="px-4 py-2.5 text-xs text-muted">
                <div>{d.owner_role}</div>
                <div>{d.default_approver_role}</div>
              </td>
              <td className="px-4 py-2.5">
                <Badge className={d.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
                  {statusLabel(d.status)}
                </Badge>
              </td>
              <td className="px-4 py-2.5">
                <div className="flex flex-wrap gap-2">
                  {editing === d.slug ? (
                    <>
                      <Button type="button" disabled={update.isPending} onClick={() => saveEdit(d)}>
                        {update.isPending ? "Đang lưu…" : "Lưu"}
                      </Button>
                      <Button type="button" variant="ghost" onClick={() => setEditing(null)}>Huỷ</Button>
                    </>
                  ) : (
                    <>
                      <Button type="button" variant="ghost" onClick={() => openEdit(d)}>Sửa</Button>
                      <Button
                        type="button"
                        variant="ghost"
                        disabled={update.isPending}
                        onClick={() =>
                          update.mutate({
                            slug: d.slug,
                            body: { status: d.status === "active" ? "inactive" : "active" },
                          })
                        }
                      >
                        {d.status === "active" ? "Tắt" : "Bật"}
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        aria-pressed={selected === d.slug}
                        onClick={() => onSelect(selected === d.slug ? null : d.slug)}
                      >
                        {selected === d.slug ? "Đang xem tuân thủ" : "Quản trị tuân thủ"}
                      </Button>
                    </>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </AdminTable>
      )}
    </section>
  );
}
