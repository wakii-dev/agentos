/**
 * Một máy chủ MCP của chuỗi: thông tin, sửa, bật/tắt, và bảng công cụ của nó (R-12).
 *
 * "Tắt máy chủ" là công tắc ngắt khẩn: `mcp_policy` từ chối mọi lời gọi tới máy chủ
 * đã tắt của chuỗi này cho tới khi bật lại (xoá mềm, đảo được). Vì tác động ngay tới
 * các quy trình đang chạy, nút tắt mở một bước xác nhận kèm lý do — cùng mẫu xác nhận
 * của màn "Cấu hình nền tảng".
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote } from "@/components/ui";
import { adminErrorMessage } from "@/lib/adminApi";
import { mcpAdminApi, SOURCE_LABEL, TOKEN_STRATEGY_LABEL, type McpServer } from "@/lib/mcpAdminApi";
import { McpServerForm } from "./McpServerForm";
import { McpToolsTable } from "./McpToolsTable";
import { mcpServersKey, ReasonField, reasonOk } from "./mcpShared";

export function McpServerCard({
  tenantId, server, onDone,
}: { tenantId: string; server: McpServer; onDone: (message: string) => void }) {
  const qc = useQueryClient();
  const sk = server.server_key;
  const [editing, setEditing] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  const toggle = useMutation({
    mutationFn: () => mcpAdminApi.updateServer(sk, { tenant_id: tenantId, enabled: !server.enabled, reason: reason.trim() }),
    onMutate: () => setError(""),
    onSuccess: (s) => {
      setToggling(false);
      setReason("");
      qc.invalidateQueries({ queryKey: mcpServersKey(tenantId) });
      onDone(`Đã ${s.enabled ? "bật" : "tắt"} máy chủ “${s.display_name}” cho chuỗi ${tenantId}.`);
    },
    onError: (e) => setError(adminErrorMessage(e, "Không đổi được trạng thái máy chủ.")),
  });

  const headingId = `mcp-server-${sk}`;
  return (
    <Card className="flex flex-col gap-4">
      <section aria-labelledby={headingId} className="flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id={headingId} className="text-base font-semibold text-ink">{server.display_name}</h3>
            <p className="font-mono text-xs text-muted">{sk} · {server.base_url}</p>
            <p className="mt-1 text-xs text-muted">
              {TOKEN_STRATEGY_LABEL[server.token_strategy]} · chờ tối đa {server.timeout_s} giây
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <Badge className={server.enabled ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
              {server.enabled ? "Đang bật" : "Đã tắt"}
            </Badge>
            <Badge className="bg-card-2 text-muted">{SOURCE_LABEL[server.source]}</Badge>
            {server.transport === "aegis" && (
              <span title="Gọi qua cổng AI của công ty (aegis)">
                <Badge className="bg-card-2 text-muted">Qua aegis</Badge>
              </span>
            )}
            <Button type="button" variant="ghost" aria-expanded={editing} onClick={() => setEditing((v) => !v)}>
              {editing ? "Đóng" : "Sửa"}
            </Button>
            <Button type="button" variant={server.enabled ? "danger" : "ghost"} aria-expanded={toggling}
              onClick={() => { setToggling((v) => !v); setError(""); }}>
              {server.enabled ? "Tắt máy chủ" : "Bật lại"}
            </Button>
          </div>
        </div>

        {toggling && (
          <div className="flex flex-col gap-3 rounded-xl border border-status-warn p-4" role="alertdialog" aria-labelledby={`${headingId}-confirm`}>
            <p id={`${headingId}-confirm`} className="text-sm font-semibold text-ink">
              {server.enabled
                ? `Tắt “${server.display_name}”: mọi bước quy trình gọi máy chủ này cho chuỗi ${tenantId} sẽ bị từ chối ngay.`
                : `Bật lại “${server.display_name}” cho chuỗi ${tenantId}.`}
            </p>
            <ReasonField id={`${headingId}-toggle-reason`} value={reason} onChange={setReason} />
            {error && <ErrorNote message={error} />}
            <div className="flex flex-wrap gap-3">
              <Button type="button" variant={server.enabled ? "danger" : "primary"}
                disabled={!reasonOk(reason) || toggle.isPending} onClick={() => toggle.mutate()}>
                {toggle.isPending ? "Đang lưu…" : server.enabled ? "Xác nhận tắt" : "Xác nhận bật"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setToggling(false)}>Huỷ</Button>
            </div>
          </div>
        )}

        {editing && (
          <McpServerForm tenantId={tenantId} server={server} onCancel={() => setEditing(false)}
            onDone={(m) => { setEditing(false); onDone(m); }} />
        )}

        <McpToolsTable key={JSON.stringify(server.allow_tools)} tenantId={tenantId} server={server} onDone={onDone} />
      </section>
    </Card>
  );
}
