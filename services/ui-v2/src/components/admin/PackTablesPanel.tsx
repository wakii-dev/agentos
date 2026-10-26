/**
 * Màn "Bảng tra cứu" của khu Quản trị hệ thống (`/admin/reference-tables`, factory S1e TD-1976).
 *
 * Bảng tra cứu (masterdata) do gói nhân viên số gieo lúc cài: "PL → nhóm phụ trách", "use case
 * → quy trình", "kết luận → mã PL + Label"… Ở đây quản trị viên xem và sửa theo từng chuỗi. Mỗi
 * lần lưu là một PHIÊN BẢN MỚI (không ghi đè), có ghi kiểm toán; quy trình đã phát hành vẫn
 * chạy với dữ liệu nó được cài, và được đánh dấu "cần phát hành lại" (đề nghị nâng cấp gửi chủ
 * quy trình). Không có biến môi trường: gói chỉ gieo giá trị ban đầu.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { packTablesApi, type PackTableRow, type PackTableView } from "@/lib/adminPackTablesApi";
import { Badge, Button, EmptyState, ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { PackTableEditor } from "@/components/admin/PackTableEditor";

export function PackTablesPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const listQ = useQuery({
    queryKey: ["admin", "pack-tables", tenantId] as const,
    queryFn: () => packTablesApi.list(tenantId),
    enabled: Boolean(tenantId),
  });
  const viewQ = useQuery({
    queryKey: ["admin", "pack-table", tenantId, name] as const,
    queryFn: () => packTablesApi.get(tenantId, name),
    enabled: Boolean(tenantId && name),
  });

  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);

  const save = useMutation({
    mutationFn: (rows: PackTableRow[]) => packTablesApi.saveVersion(tenantId, name, viewQ.data?.version ?? "", rows),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (view) => {
      const flagged = view.flagged?.length ?? 0;
      setSaved(`Đã lưu bảng “${view.name}” thành phiên bản ${view.version}.`
        + (flagged ? ` ${flagged} quy trình được đánh dấu cần phát hành lại.` : ""));
      qc.setQueryData(["admin", "pack-table", tenantId, name], view);
      qc.invalidateQueries({ queryKey: ["admin", "pack-tables", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được bảng tra cứu.")),
  });

  const republish = useMutation({
    mutationFn: (workflowId: string) => packTablesApi.republish(workflowId),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (out) => {
      setSaved(out.status === "published"
        ? `Đã phát hành lại quy trình ${out.workflow_id} thành phiên bản ${out.version} với bảng mới nhất.`
        : `Quy trình ${out.workflow_id} đã dùng bảng mới nhất — không tạo phiên bản mới.`);
      qc.invalidateQueries({ queryKey: ["admin", "pack-table", tenantId, name] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không phát hành lại được quy trình.")),
  });

  const tables = listQ.data?.tables ?? [];
  const view = viewQ.data;
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-pack-tables-heading">
      <h2 id="admin-pack-tables-heading" className="text-base font-semibold text-ink">Bảng tra cứu</h2>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="admin-pack-tables-tenant">
          <SelectInput id="admin-pack-tables-tenant" value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setName(""); setSaved(""); setError(""); }}>
            {(tenantRows ?? []).map((t) => (
              <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {listQ.isLoading && <Spinner label="Đang tải danh sách bảng…" />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, "Không tải được danh sách bảng.")} />}
      {listQ.isSuccess && tables.length === 0 && (
        <EmptyState title="Chuỗi này chưa có bảng tra cứu" hint="Bảng được gieo khi cài gói nhân viên số có dùng masterdata." />
      )}
      {tables.length > 0 && (
        <AdminTable caption="Bảng tra cứu của chuỗi" columns={["Bảng", "Mô tả", "Phiên bản", "Số dòng", "Gói", ""]}>
          {tables.map((t) => (
            <tr key={t.name} className="border-t border-line">
              <td className="px-4 py-3 font-mono text-xs text-ink">{t.name}</td>
              <td className="px-4 py-3 text-muted">{t.description}</td>
              <td className="px-4 py-3">{t.version}</td>
              <td className="px-4 py-3">{t.row_count}</td>
              <td className="px-4 py-3 text-muted">{t.pack_id}</td>
              <td className="px-4 py-3">
                <Button variant="ghost" aria-label={`Mở bảng ${t.name}`} aria-pressed={name === t.name}
                  onClick={() => { setName(t.name); setSaved(""); setError(""); }}>Mở</Button>
              </td>
            </tr>
          ))}
        </AdminTable>
      )}
      {name && viewQ.isLoading && <Spinner label="Đang tải bảng…" />}
      {name && viewQ.isError && <ErrorNote message={adminErrorMessage(viewQ.error, "Không tải được bảng.")} />}
      {view && (
        <div className="flex flex-col gap-4" aria-label={`Bảng ${view.name}`} role="region">
          <h3 className="text-sm font-semibold text-ink">{view.name} — phiên bản {view.version}</h3>
          <PackTableEditor name={view.name} version={view.version} columns={view.columns} rows={view.rows}
            busy={save.isPending} onSave={(rows) => save.mutate(rows)} />
          <BoundWorkflows view={view} busy={republish.isPending}
            onRepublish={(workflowId) => republish.mutate(workflowId)} />
          <p className="text-xs text-muted">Lịch sử phiên bản: {view.versions.map((v) => v.version).join(" · ")}</p>
        </div>
      )}
    </section>
  );
}

function BoundWorkflows({
  view, busy, onRepublish,
}: { view: PackTableView; busy: boolean; onRepublish: (workflowId: string) => void }) {
  if (view.bound_workflows.length === 0) {
    return <p className="text-sm text-muted">Chưa có quy trình nào dùng bảng này.</p>;
  }
  return (
    <AdminTable caption={`Quy trình dùng bảng ${view.name}`} columns={["Quy trình", "Trạng thái", "Đang dùng phiên bản", "", ""]} minWidth="44rem">
      {view.bound_workflows.map((b) => (
        <tr key={b.workflow_id} className="border-t border-line">
          <td className="px-4 py-3 text-ink">{b.workflow_name}</td>
          <td className="px-4 py-3 text-muted">{b.workflow_status}</td>
          <td className="px-4 py-3">{b.bound_version}</td>
          <td className="px-4 py-3">
            {b.stale
              ? <Badge className="bg-status-warn-bg text-status-warn">Cần phát hành lại</Badge>
              : <Badge className="bg-status-ok-bg text-status-ok">Mới nhất</Badge>}
          </td>
          <td className="px-4 py-3">
            {b.stale && (
              <Button variant="ghost" disabled={busy} onClick={() => onRepublish(b.workflow_id)}
                aria-label={`Phát hành lại ${b.workflow_name} với bảng mới nhất`}>
                Phát hành lại với bảng mới nhất
              </Button>
            )}
          </td>
        </tr>
      ))}
    </AdminTable>
  );
}

