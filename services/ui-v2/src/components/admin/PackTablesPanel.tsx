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
import { SETTINGS_SHARED_MSG } from "@/components/admin/KbSettingsPanel.messages";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  saved: { id: "admin.pack-tables.saved", defaultMessage: "Đã lưu bảng “{name}” thành phiên bản {version}.", description: "Thông báo lưu bảng; {name} = tên bảng, {version} = phiên bản mới" },
  flagged: { id: "admin.pack-tables.flagged", defaultMessage: " {n, plural, other {# quy trình được đánh dấu cần phát hành lại.}}", description: "Hậu tố khi lưu làm quy trình cần phát hành lại; giữ dấu cách đầu; {n} = số quy trình" },
  saveError: { id: "admin.pack-tables.save-error", defaultMessage: "Không lưu được bảng tra cứu.", description: "Lỗi lưu bảng" },
  republished: { id: "admin.pack-tables.republished", defaultMessage: "Đã phát hành lại quy trình {workflow} thành phiên bản {version} với bảng mới nhất.", description: "Thông báo phát hành lại; {workflow} = mã quy trình" },
  upToDate: { id: "admin.pack-tables.up-to-date", defaultMessage: "Quy trình {workflow} đã dùng bảng mới nhất — không tạo phiên bản mới.", description: "Thông báo quy trình đã mới nhất" },
  republishError: { id: "admin.pack-tables.republish-error", defaultMessage: "Không phát hành lại được quy trình.", description: "Lỗi phát hành lại" },
  title: { id: "admin.pack-tables.title", defaultMessage: "Bảng tra cứu", description: "Tiêu đề màn Bảng tra cứu" },
  ownTenant: { id: "admin.pack-tables.own-tenant", defaultMessage: "Chuỗi của bạn: {entity}", description: "Chuỗi của người sửa bảng, không có quyền chọn chuỗi khác" },
  loadingList: { id: "admin.pack-tables.loading-list", defaultMessage: "Đang tải danh sách bảng…", description: "Spinner tải danh sách bảng" },
  listError: { id: "admin.pack-tables.list-error", defaultMessage: "Không tải được danh sách bảng.", description: "Lỗi tải danh sách bảng" },
  emptyTitle: { id: "admin.pack-tables.empty-title", defaultMessage: "Chuỗi này chưa có bảng tra cứu", description: "Trạng thái rỗng" },
  emptyHint: { id: "admin.pack-tables.empty-hint", defaultMessage: "Bảng được gieo khi cài gói nhân viên số có dùng masterdata.", description: "Gợi ý trạng thái rỗng" },
  listCaption: { id: "admin.pack-tables.list-caption", defaultMessage: "Bảng tra cứu của chuỗi", description: "Caption bảng danh sách" },
  colTable: { id: "admin.pack-tables.col-table", defaultMessage: "Bảng", description: "Cột tên bảng" },
  colDesc: { id: "admin.pack-tables.col-description", defaultMessage: "Mô tả", description: "Cột mô tả" },
  colVersion: { id: "admin.pack-tables.col-version", defaultMessage: "Phiên bản", description: "Cột phiên bản" },
  colRows: { id: "admin.pack-tables.col-rows", defaultMessage: "Số dòng", description: "Cột số dòng" },
  colPack: { id: "admin.pack-tables.col-pack", defaultMessage: "Gói", description: "Cột gói nhân viên số" },
  openAria: { id: "admin.pack-tables.open-aria", defaultMessage: "Mở bảng {name}", description: "aria-label nút mở bảng" },
  open: { id: "admin.pack-tables.open", defaultMessage: "Mở", description: "Nút mở bảng" },
  loadingTable: { id: "admin.pack-tables.loading-table", defaultMessage: "Đang tải bảng…", description: "Spinner tải một bảng" },
  tableError: { id: "admin.pack-tables.table-error", defaultMessage: "Không tải được bảng.", description: "Lỗi tải một bảng" },
  regionAria: { id: "admin.pack-tables.region-aria", defaultMessage: "Bảng {name}", description: "aria-label vùng sửa bảng" },
  heading: { id: "admin.pack-tables.table-heading", defaultMessage: "{name} — phiên bản {version}", description: "Tiêu đề bảng đang mở" },
  history: { id: "admin.pack-tables.history", defaultMessage: "Lịch sử phiên bản: {versions}", description: "Danh sách phiên bản; {versions} = các phiên bản cách nhau ·" },
  noBound: { id: "admin.pack-tables.no-bound", defaultMessage: "Chưa có quy trình nào dùng bảng này.", description: "Không có quy trình dùng bảng" },
  boundCaption: { id: "admin.pack-tables.bound-caption", defaultMessage: "Quy trình dùng bảng {name}", description: "Caption bảng quy trình dùng bảng" },
  colWorkflow: { id: "admin.pack-tables.col-workflow", defaultMessage: "Quy trình", description: "Cột quy trình" },
  colStatus: { id: "admin.pack-tables.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colBound: { id: "admin.pack-tables.col-bound-version", defaultMessage: "Đang dùng phiên bản", description: "Cột phiên bản quy trình đang dùng" },
  colTableStatus: { id: "admin.pack-tables.col-table-status", defaultMessage: "Tình trạng bảng", description: "Cột cho biết quy trình có dùng bản mới nhất của bảng" },
  stale: { id: "admin.pack-tables.stale", defaultMessage: "Cần phát hành lại", description: "Badge quy trình dùng bảng cũ" },
  latest: { id: "admin.pack-tables.latest", defaultMessage: "Mới nhất", description: "Badge quy trình dùng bảng mới nhất" },
  republishAria: { id: "admin.pack-tables.republish-aria", defaultMessage: "Phát hành lại {workflow} với bảng mới nhất", description: "aria-label nút phát hành lại; {workflow} = tên quy trình" },
  republish: { id: "admin.pack-tables.republish", defaultMessage: "Phát hành lại với bảng mới nhất", description: "Nút phát hành lại" },
});

export function PackTablesPanel({ canChooseTenant }: { canChooseTenant: boolean }) {
  const qc = useQueryClient();
  const [selectedTenant, setSelectedTenant] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({
    queryKey: ["admin", "tenants"],
    queryFn: () => adminApi.adminListTenants(),
    enabled: canChooseTenant,
  });
  const requestedTenant = canChooseTenant ? selectedTenant : undefined;
  const listKey = ["admin", "pack-tables", requestedTenant] as const;
  const listQ = useQuery({
    queryKey: listKey,
    queryFn: () => packTablesApi.list(requestedTenant),
    enabled: !canChooseTenant || Boolean(selectedTenant),
  });
  const tenantId = listQ.isSuccess ? listQ.data.tenant_id : "";
  const tables = listQ.isSuccess ? listQ.data.tables : [];
  const tableIsListed = tables.some((table) => table.name === name);
  const viewQ = useQuery({
    queryKey: ["admin", "pack-table", tenantId, name] as const,
    queryFn: () => packTablesApi.get(tenantId, name),
    enabled: tableIsListed,
  });

  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (canChooseTenant && !selectedTenant && tenantRows?.length) setSelectedTenant(tenantRows[0].slug);
  }, [canChooseTenant, tenantRows, selectedTenant]);

  const save = useMutation({
    mutationFn: (rows: PackTableRow[]) => packTablesApi.saveVersion(tenantId, name, viewQ.data?.version ?? "", rows),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (view) => {
      const flagged = view.flagged?.length ?? 0;
      setSaved(t(MSG.saved, { name: view.name, version: view.version })
        + (flagged ? t(MSG.flagged, { n: flagged }) : ""));
      qc.setQueryData(["admin", "pack-table", tenantId, name], view);
      qc.invalidateQueries({ queryKey: listKey });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const republish = useMutation({
    mutationFn: (workflowId: string) => packTablesApi.republish(workflowId),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (out) => {
      setSaved(out.status === "published"
        ? t(MSG.republished, { workflow: out.workflow_id, version: out.version })
        : t(MSG.upToDate, { workflow: out.workflow_id }));
      qc.invalidateQueries({ queryKey: ["admin", "pack-table", tenantId, name] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.republishError))),
  });

  const view = tableIsListed && !viewQ.isError ? viewQ.data : undefined;
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-pack-tables-heading">
      <h2 id="admin-pack-tables-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      {canChooseTenant && <div className="flex flex-wrap items-end gap-3">
        <Field label={t(SETTINGS_SHARED_MSG.tenantField)} id="admin-pack-tables-tenant">
          <SelectInput id="admin-pack-tables-tenant" value={selectedTenant}
            onChange={(e) => { setSelectedTenant(e.target.value); setName(""); setSaved(""); setError(""); }}>
            {(tenantRows ?? []).map((tn) => (
              <option key={tn.slug} value={tn.slug}>{tn.sub_label || tn.display_name || tn.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>}
      {!canChooseTenant && tenantId && <p className="text-sm text-muted">{t(MSG.ownTenant, { entity: tenantId })}</p>}
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {listQ.isLoading && <Spinner label={t(MSG.loadingList)} />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, t(MSG.listError))} />}
      {listQ.isSuccess && tables.length === 0 && (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      )}
      {tables.length > 0 && (
        <AdminTable caption={t(MSG.listCaption)} columns={[t(MSG.colTable), t(MSG.colDesc), t(MSG.colVersion), t(MSG.colRows), t(MSG.colPack), ""]}>
          {tables.map((tb) => (
            <tr key={tb.name} className="border-t border-line">
              <td className="px-4 py-3 font-mono text-xs text-ink">{tb.name}</td>
              <td className="px-4 py-3 text-muted" data-i18n="user-content">{tb.description}</td>
              <td className="px-4 py-3">{tb.version}</td>
              <td className="px-4 py-3">{tb.row_count}</td>
              <td className="px-4 py-3 text-muted">{tb.pack_id}</td>
              <td className="px-4 py-3">
                <Button variant="ghost" aria-label={t(MSG.openAria, { name: tb.name })} aria-pressed={name === tb.name}
                  onClick={() => { setName(tb.name); setSaved(""); setError(""); }}>{t(MSG.open)}</Button>
              </td>
            </tr>
          ))}
        </AdminTable>
      )}
      {name && viewQ.isLoading && <Spinner label={t(MSG.loadingTable)} />}
      {name && viewQ.isError && <ErrorNote message={adminErrorMessage(viewQ.error, t(MSG.tableError))} />}
      {view && (
        <div className="flex flex-col gap-4" aria-label={t(MSG.regionAria, { name: view.name })} role="region">
          <h3 className="text-sm font-semibold text-ink">{t(MSG.heading, { name: view.name, version: view.version })}</h3>
          <PackTableEditor key={`${tenantId}/${view.name}`} name={view.name} version={view.version} columns={view.columns} rows={view.rows}
            busy={save.isPending} onSave={(rows) => save.mutate(rows)} />
          <BoundWorkflows view={view} busy={republish.isPending}
            onRepublish={(workflowId) => republish.mutate(workflowId)} />
          <p className="text-xs text-muted">{t(MSG.history, { versions: view.versions.map((v) => v.version).join(" · ") })}</p>
        </div>
      )}
    </section>
  );
}

function BoundWorkflows({
  view, busy, onRepublish,
}: { view: PackTableView; busy: boolean; onRepublish: (workflowId: string) => void }) {
  if (view.bound_workflows.length === 0) {
    return <p className="text-sm text-muted">{t(MSG.noBound)}</p>;
  }
  return (
    <AdminTable caption={t(MSG.boundCaption, { name: view.name })} columns={[t(MSG.colWorkflow), t(MSG.colStatus), t(MSG.colBound), t(MSG.colTableStatus), ""]} minWidth="44rem">
      {view.bound_workflows.map((b) => (
        <tr key={b.workflow_id} className="border-t border-line">
          <td className="px-4 py-3 text-ink" data-i18n="user-content">{workflowDisplayName(b.workflow_name, b.workflow_id).text}</td>
          <td className="px-4 py-3 text-muted">{b.workflow_status}</td>
          <td className="px-4 py-3">{b.bound_version}</td>
          <td className="px-4 py-3">
            {b.stale
              ? <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.stale)}</Badge>
              : <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.latest)}</Badge>}
          </td>
          <td className="px-4 py-3">
            {b.stale && (
              <Button variant="ghost" disabled={busy} onClick={() => onRepublish(b.workflow_id)}
                aria-label={t(MSG.republishAria, { workflow: workflowDisplayName(b.workflow_name, b.workflow_id).text })}>
                {t(MSG.republish)}
              </Button>
            )}
          </td>
        </tr>
      ))}
    </AdminTable>
  );
}

