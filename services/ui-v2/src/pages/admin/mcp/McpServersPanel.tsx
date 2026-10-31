/**
 * Màn "Kết nối hệ thống" — danh mục máy chủ + công cụ MCP của một chuỗi (R-12).
 *
 * Luồng của quản trị viên: chọn chuỗi → xem trạng thái cổng MCP → "Làm mới danh mục"
 * (kéo `tools/list` từ cổng, chạy bằng chính quyền của người bấm) → xác nhận nhãn
 * đọc/ghi + mức uỷ quyền của từng công cụ → chọn công cụ chuỗi được dùng. Thêm / sửa /
 * tắt máy chủ cũng ở đây. Cơ sở dữ liệu là nguồn sự thật; env chỉ là giá trị khởi tạo,
 * nên mọi thay đổi có hiệu lực ngay, không cần triển khai lại.
 */
import { defineMessages, t } from "@/lib/i18n";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner } from "@/components/ui";
import { Disclosure, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { mcpAdminApi, type McpRefreshReport, type McpServerList } from "@/lib/mcpAdminApi";
import { McpServerCard } from "./McpServerCard";
import { McpServerForm } from "./McpServerForm";
import { mcpServersKey } from "./mcpShared";

const MSG = defineMessages({
  gateway: { id: "admin.mcp.servers.gateway", defaultMessage: "Cổng MCP:", description: "Nhãn trạng thái cổng MCP (có dấu hai chấm)" },
  configured: { id: "admin.mcp.servers.gateway-configured", defaultMessage: "Đã cấu hình", description: "Huy hiệu: cổng MCP đã cấu hình" },
  notConfigured: { id: "admin.mcp.servers.gateway-not-configured", defaultMessage: "Chưa cấu hình", description: "Huy hiệu: cổng MCP chưa cấu hình" },
  viaGateway: { id: "admin.mcp.servers.transport-gateway", defaultMessage: "Gọi qua cổng MCP", description: "Huy hiệu: gọi công cụ qua cổng MCP" },
  legacy: { id: "admin.mcp.servers.transport-legacy", defaultMessage: "Gọi trực tiếp (chế độ chuyển tiếp)", description: "Huy hiệu: gọi trực tiếp, chế độ chuyển tiếp" },
  summary: { id: "admin.mcp.servers.refresh.summary", defaultMessage: "Cổng trả {seen} công cụ · cập nhật {upserted} · tắt {disabled} · bỏ qua {skipped}", description: "Tóm tắt kết quả làm mới danh mục; các biến là số công cụ" },
  disabled: { id: "admin.mcp.servers.refresh.disabled", defaultMessage: "Đã tắt (không còn trên cổng): {tools}", description: "Danh sách công cụ bị tắt vì không còn trên cổng; {tools} = danh sách" },
  drift: { id: "admin.mcp.servers.refresh.label-drift", defaultMessage: "Hệ thống nguồn nay ghi là chỉ đọc, vẫn giữ nhãn GHI cho tới khi quản trị đổi nhãn (kèm lý do): {tools}", description: "Cảnh báo công cụ ghi mà nguồn nay báo chỉ đọc; {tools} = danh sách" },
  skipped: { id: "admin.mcp.servers.refresh.skipped", defaultMessage: "Bỏ qua {name}: {reason}", description: "Công cụ bị bỏ qua khi làm mới; {name} = công cụ, {reason} = lý do" },
  serverError: { id: "admin.mcp.servers.refresh.server-error", defaultMessage: "Không làm mới được máy chủ {server} (các máy chủ khác vẫn được làm mới): {error}", description: "Lỗi làm mới một máy chủ; {server} = mã máy chủ, {error} = chi tiết" },
  refreshError: { id: "admin.mcp.servers.refresh.error", defaultMessage: "Không làm mới được danh mục từ cổng MCP.", description: "Lỗi chung khi làm mới danh mục" },
  heading: { id: "admin.mcp.servers.heading", defaultMessage: "Máy chủ và công cụ MCP", description: "Tiêu đề khối máy chủ và công cụ MCP" },
  tenant: { id: "admin.mcp.servers.tenant", defaultMessage: "Chuỗi (tenant)", description: "Nhãn ô chọn pháp nhân (chuỗi)" },
  refreshing: { id: "admin.mcp.servers.refreshing", defaultMessage: "Đang làm mới…", description: "Nút làm mới khi đang chạy" },
  refresh: { id: "admin.mcp.servers.refresh", defaultMessage: "Làm mới danh mục", description: "Nút làm mới danh mục công cụ từ cổng MCP" },
  tenantsError: { id: "admin.mcp.servers.tenants-error", defaultMessage: "Không tải được danh sách chuỗi.", description: "Lỗi tải danh sách pháp nhân (chuỗi)" },
  addOpen: { id: "admin.mcp.servers.add-open", defaultMessage: "+ Thêm máy chủ", description: "Nút mở form thêm máy chủ" },
  addClose: { id: "admin.mcp.servers.add-close", defaultMessage: "Đóng form thêm máy chủ", description: "Nút đóng form thêm máy chủ" },
  loading: { id: "admin.mcp.servers.loading", defaultMessage: "Đang tải danh mục kết nối…", description: "Spinner khi tải danh mục" },
  loadError: { id: "admin.mcp.servers.load-error", defaultMessage: "Không tải được danh mục kết nối.", description: "Lỗi tải danh mục" },
  empty: { id: "admin.mcp.servers.empty", defaultMessage: "Chuỗi này chưa có máy chủ MCP nào", description: "Trạng thái rỗng: pháp nhân chưa có máy chủ MCP" },
  emptyHint: { id: "admin.mcp.servers.empty-hint", defaultMessage: "Bấm “Làm mới danh mục” để lấy công cụ từ cổng MCP, hoặc “Thêm máy chủ” để khai báo tay.", description: "Gợi ý trạng thái rỗng (tên nút trong ngoặc kép phải khớp nhãn nút)" },
});

function GatewayStatus({ gateway }: { gateway: McpServerList["gateway"] }) {
  const ok = gateway.configured;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm" role="status">
      <span className="text-muted">{t(MSG.gateway)}</span>
      <Badge className={ok ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
        {ok ? t(MSG.configured) : t(MSG.notConfigured)}
      </Badge>
      <Badge className="bg-card-2 text-muted">
        {gateway.transport === "gateway" ? t(MSG.viaGateway) : t(MSG.legacy)}
      </Badge>
    </div>
  );
}

function RefreshSummary({ report }: { report: McpRefreshReport }) {
  return (
    <Card className="flex flex-col gap-1 text-sm" >
      <p className="font-semibold text-ink">
        {t(MSG.summary, {
          seen: report.seen, upserted: report.upserted.length, disabled: report.disabled.length, skipped: report.skipped.length,
        })}
      </p>
      {report.disabled.length > 0 && <p className="text-muted">{t(MSG.disabled, { tools: report.disabled.join(", ") })}</p>}
      {report.label_drift.length > 0 && (
        <p className="text-status-warn">
          {t(MSG.drift, { tools: report.label_drift.join(", ") })}
        </p>
      )}
      {report.skipped.map((s) => (
        <p key={s.name} className="text-status-warn">{t(MSG.skipped, { name: s.name, reason: s.reason })}</p>
      ))}
      {report.per_server_errors.map((e) => (
        <p key={e.server_key} className="text-status-warn">
          {t(MSG.serverError, { server: e.server_key, error: e.error })}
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
    onError: (e) => setError(adminErrorMessage(e, t(MSG.refreshError))),
  });

  const done = (message: string) => { setError(""); setSaved(message); };
  const servers = listQ.data?.servers ?? [];

  return (
    <section className="flex flex-col gap-5" aria-labelledby="mcp-admin-heading">
      <h2 id="mcp-admin-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>

      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(MSG.tenant)} id="mcp-admin-tenant">
          <SelectInput
            id="mcp-admin-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); setReport(null); }}
          >
            {(tenantRows ?? []).map((row) => (
              <option key={row.slug} value={row.slug}>{row.sub_label || row.display_name || row.slug}</option>
            ))}
          </SelectInput>
        </Field>
        <Button type="button" disabled={!tenantId || refresh.isPending} onClick={() => refresh.mutate()}>
          {refresh.isPending ? t(MSG.refreshing) : t(MSG.refresh)}
        </Button>
      </div>

      {listQ.data && <GatewayStatus gateway={listQ.data.gateway} />}
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {tenantsQ.isError && <ErrorNote message={adminErrorMessage(tenantsQ.error, t(MSG.tenantsError))} />}
      {report && <RefreshSummary report={report} />}

      {tenantId && (
        <Disclosure id="mcp-add-server" open={adding} onToggle={() => setAdding((v) => !v)}
          openLabel={t(MSG.addOpen)} closeLabel={t(MSG.addClose)}>
          <Card>
            <McpServerForm tenantId={tenantId} onCancel={() => setAdding(false)}
              onDone={(m) => { setAdding(false); done(m); }} />
          </Card>
        </Disclosure>
      )}

      {listQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, t(MSG.loadError))} />}
      {listQ.isSuccess && servers.length === 0 && (
        <EmptyState
          title={t(MSG.empty)}
          hint={t(MSG.emptyHint)}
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
