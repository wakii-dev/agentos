/**
 * Màn "Kết nối hệ thống" — danh mục máy chủ + công cụ MCP của một chuỗi (R-12).
 *
 * Luồng của quản trị viên: chọn chuỗi → xem trạng thái cổng MCP → "Làm mới danh mục"
 * (kéo `tools/list` từ cổng, chạy bằng chính quyền của người bấm) → xác nhận nhãn
 * đọc/ghi + mức uỷ quyền của từng công cụ → chọn công cụ chuỗi được dùng. Thêm / sửa /
 * tắt máy chủ cũng ở đây. Cơ sở dữ liệu là nguồn sự thật; env chỉ là giá trị khởi tạo,
 * nên mọi thay đổi có hiệu lực ngay, không cần triển khai lại.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner } from "@/components/ui";
import { Disclosure, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { mcpAdminApi, type McpRefreshReport, type McpServerList } from "@/lib/mcpAdminApi";
import { McpServerCard } from "./McpServerCard";
import { McpServerForm } from "./McpServerForm";
import { mcpServersKey } from "./mcpShared";

function GatewayStatus({ gateway }: { gateway: McpServerList["gateway"] }) {
  const ok = gateway.configured;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm" role="status">
      <span className="text-muted">Cổng MCP:</span>
      <Badge className={ok ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
        {ok ? "Đã cấu hình" : "Chưa cấu hình"}
      </Badge>
      <Badge className="bg-card-2 text-muted">
        {gateway.transport === "gateway" ? "Gọi qua cổng MCP" : "Gọi trực tiếp (chế độ chuyển tiếp)"}
      </Badge>
    </div>
  );
}

function RefreshSummary({ report }: { report: McpRefreshReport }) {
  return (
    <Card className="flex flex-col gap-1 text-sm" >
      <p className="font-semibold text-ink">
        Cổng trả {report.seen} công cụ · cập nhật {report.upserted.length} · tắt {report.disabled.length} · bỏ qua {report.skipped.length}
      </p>
      {report.disabled.length > 0 && <p className="text-muted">Đã tắt (không còn trên cổng): {report.disabled.join(", ")}</p>}
      {report.label_drift.length > 0 && (
        <p className="text-status-warn">
          Hệ thống nguồn nay ghi là chỉ đọc, vẫn giữ nhãn GHI cho tới khi quản trị đổi nhãn (kèm lý do): {report.label_drift.join(", ")}
        </p>
      )}
      {report.skipped.map((s) => (
        <p key={s.name} className="text-status-warn">Bỏ qua {s.name}: {s.reason}</p>
      ))}
      {report.per_server_errors.map((e) => (
        <p key={e.server_key} className="text-status-warn">
          Không làm mới được máy chủ {e.server_key} (các máy chủ khác vẫn được làm mới): {e.error}
        </p>
      ))}
    </Card>
  );
}

export function McpServersPanel() {
  const [tenantId, setTenantId] = useState("");
  const [adding, setAdding] = useState(false);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [report, setReport] = useState<McpRefreshReport | null>(null);

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);

  const listQ = useQuery({
    queryKey: mcpServersKey(tenantId),
    queryFn: () => mcpAdminApi.listServers(tenantId),
    enabled: Boolean(tenantId),
  });

  const refresh = useMutation({
    mutationFn: () => mcpAdminApi.refresh(tenantId),
    onMutate: () => { setError(""); setSaved(""); setReport(null); },
    onSuccess: (r) => { setReport(r); listQ.refetch(); },
    onError: (e) => setError(adminErrorMessage(e, "Không làm mới được danh mục từ cổng MCP.")),
  });

  const done = (message: string) => { setError(""); setSaved(message); };
  const servers = listQ.data?.servers ?? [];

  return (
    <section className="flex flex-col gap-5" aria-labelledby="mcp-admin-heading">
      <h2 id="mcp-admin-heading" className="text-base font-semibold text-ink">Máy chủ và công cụ MCP</h2>

      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="mcp-admin-tenant">
          <SelectInput
            id="mcp-admin-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); setReport(null); }}
          >
            {(tenantRows ?? []).map((t) => (
              <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
            ))}
          </SelectInput>
        </Field>
        <Button type="button" disabled={!tenantId || refresh.isPending} onClick={() => refresh.mutate()}>
          {refresh.isPending ? "Đang làm mới…" : "Làm mới danh mục"}
        </Button>
      </div>

      {listQ.data && <GatewayStatus gateway={listQ.data.gateway} />}
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {tenantsQ.isError && <ErrorNote message={adminErrorMessage(tenantsQ.error, "Không tải được danh sách chuỗi.")} />}
      {report && <RefreshSummary report={report} />}

      {tenantId && (
        <Disclosure id="mcp-add-server" open={adding} onToggle={() => setAdding((v) => !v)}
          openLabel="+ Thêm máy chủ" closeLabel="Đóng form thêm máy chủ">
          <Card>
            <McpServerForm tenantId={tenantId} onCancel={() => setAdding(false)}
              onDone={(m) => { setAdding(false); done(m); }} />
          </Card>
        </Disclosure>
      )}

      {listQ.isLoading && <Spinner label="Đang tải danh mục kết nối…" />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, "Không tải được danh mục kết nối.")} />}
      {listQ.isSuccess && servers.length === 0 && (
        <EmptyState
          title="Chuỗi này chưa có máy chủ MCP nào"
          hint="Bấm “Làm mới danh mục” để lấy công cụ từ cổng MCP, hoặc “Thêm máy chủ” để khai báo tay."
        />
      )}

      <div className="flex flex-col gap-4">
        {servers.map((s) => (
          <McpServerCard key={s.server_key} tenantId={tenantId} server={s} onDone={done} />
        ))}
      </div>
    </section>
  );
}
