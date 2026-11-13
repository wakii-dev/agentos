/**
 * Một máy chủ MCP của chuỗi: thông tin, sửa, bật/tắt, và bảng công cụ của nó (R-12).
 *
 * "Tắt máy chủ" là công tắc ngắt khẩn: `mcp_policy` từ chối mọi lời gọi tới máy chủ
 * đã tắt của chuỗi này cho tới khi bật lại (xoá mềm, đảo được). Vì tác động ngay tới
 * các quy trình đang chạy, nút tắt mở một bước xác nhận kèm lý do — cùng mẫu xác nhận
 * của màn "Cấu hình nền tảng".
 */
import { defineMessages, t } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote } from "@/components/ui";
import { adminErrorMessage } from "@/lib/adminApi";
import { mcpAdminApi, SOURCE_LABEL, TOKEN_STRATEGY_LABEL, type McpServer } from "@/lib/mcpAdminApi";
import { McpServerForm } from "./McpServerForm";
import { McpToolsTable } from "./McpToolsTable";
import { mcpServersKey, ReasonField, reasonOk } from "./mcpShared";

const MSG = defineMessages({
  enabledDone: { id: "admin.mcp.servers.card.enabled-done", defaultMessage: "Đã bật máy chủ “{name}” cho chuỗi {entity}.", description: "Thông báo sau khi bật máy chủ; {name} = tên máy chủ, {entity} = mã pháp nhân (chuỗi)" },
  disabledDone: { id: "admin.mcp.servers.card.disabled-done", defaultMessage: "Đã tắt máy chủ “{name}” cho chuỗi {entity}.", description: "Thông báo sau khi tắt máy chủ; {name} = tên máy chủ, {entity} = mã pháp nhân (chuỗi)" },
  toggleError: { id: "admin.mcp.servers.card.toggle-error", defaultMessage: "Không đổi được trạng thái máy chủ.", description: "Lỗi chung khi bật/tắt máy chủ" },
  timeout: { id: "admin.mcp.servers.card.timeout", defaultMessage: "{strategy} · chờ tối đa {seconds} giây", description: "Dòng thông tin máy chủ; {strategy} = cách lấy mã truy cập, {seconds} = thời gian chờ" },
  on: { id: "admin.mcp.servers.card.on", defaultMessage: "Đang bật", description: "Huy hiệu: máy chủ đang bật" },
  off: { id: "admin.mcp.servers.card.off", defaultMessage: "Đã tắt", description: "Huy hiệu: máy chủ đã tắt" },
  aegisTitle: { id: "admin.mcp.servers.card.aegis-title", defaultMessage: "Gọi qua cổng AI của công ty (aegis)", description: "Tooltip huy hiệu aegis" },
  aegis: { id: "admin.mcp.servers.card.aegis", defaultMessage: "Qua aegis", description: "Huy hiệu: gọi qua cổng aegis" },
  close: { id: "admin.mcp.servers.card.close", defaultMessage: "Đóng", description: "Nút đóng form sửa máy chủ" },
  edit: { id: "admin.mcp.servers.card.edit", defaultMessage: "Sửa", description: "Nút mở form sửa máy chủ" },
  disable: { id: "admin.mcp.servers.card.disable", defaultMessage: "Tắt máy chủ", description: "Nút tắt khẩn máy chủ" },
  enable: { id: "admin.mcp.servers.card.enable", defaultMessage: "Bật lại", description: "Nút bật lại máy chủ" },
  confirmDisable: { id: "admin.mcp.servers.card.confirm-disable-text", defaultMessage: "Tắt “{name}”: mọi bước quy trình gọi máy chủ này cho chuỗi {entity} sẽ bị từ chối ngay.", description: "Câu xác nhận tắt máy chủ; {name} = tên máy chủ, {entity} = mã pháp nhân" },
  confirmEnable: { id: "admin.mcp.servers.card.confirm-enable-text", defaultMessage: "Bật lại “{name}” cho chuỗi {entity}.", description: "Câu xác nhận bật lại máy chủ; {name} = tên máy chủ, {entity} = mã pháp nhân" },
  saving: { id: "admin.mcp.servers.card.saving", defaultMessage: "Đang lưu…", description: "Nút xác nhận khi đang gửi" },
  yesDisable: { id: "admin.mcp.servers.card.yes-disable", defaultMessage: "Xác nhận tắt", description: "Nút xác nhận tắt máy chủ" },
  yesEnable: { id: "admin.mcp.servers.card.yes-enable", defaultMessage: "Xác nhận bật", description: "Nút xác nhận bật máy chủ" },
  cancel: { id: "admin.mcp.servers.card.cancel", defaultMessage: "Huỷ", description: "Nút huỷ bật/tắt" },
});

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
      onDone(t(s.enabled ? MSG.enabledDone : MSG.disabledDone, { name: s.display_name, entity: tenantId }));
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.toggleError))),
  });

  const headingId = `mcp-server-${sk}`;
  return (
    <Card className="flex flex-col gap-4">
      <section aria-labelledby={headingId} className="flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id={headingId} className="text-base font-semibold text-ink" data-i18n="user-content">{server.display_name}</h3>
            <p className="font-mono text-xs text-muted">{sk} · {server.base_url}</p>
            <p className="mt-1 text-xs text-muted" title={enumTitle(server.token_strategy)}>
              {t(MSG.timeout, { strategy: enumLabel(TOKEN_STRATEGY_LABEL, server.token_strategy, "TOKEN_STRATEGY_LABEL"), seconds: server.timeout_s })}
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <Badge className={server.enabled ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
              {server.enabled ? t(MSG.on) : t(MSG.off)}
            </Badge>
            <Badge className="bg-card-2 text-muted" title={enumTitle(server.source)}>{enumLabel(SOURCE_LABEL, server.source, "SOURCE_LABEL")}</Badge>
            {server.transport === "aegis" && (
              <span title={t(MSG.aegisTitle)}>
                <Badge className="bg-card-2 text-muted">{t(MSG.aegis)}</Badge>
              </span>
            )}
            <Button type="button" variant="ghost" aria-expanded={editing} onClick={() => setEditing((v) => !v)}>
              {editing ? t(MSG.close) : t(MSG.edit)}
            </Button>
            <Button type="button" variant={server.enabled ? "danger" : "ghost"} aria-expanded={toggling}
              onClick={() => { setToggling((v) => !v); setError(""); }}>
              {server.enabled ? t(MSG.disable) : t(MSG.enable)}
            </Button>
          </div>
        </div>

        {toggling && (
          <div className="flex flex-col gap-3 rounded-xl border border-status-warn p-4" role="alertdialog" aria-labelledby={`${headingId}-confirm`}>
            <p id={`${headingId}-confirm`} className="text-sm font-semibold text-ink">
              {server.enabled
                ? t(MSG.confirmDisable, { name: server.display_name, entity: tenantId })
                : t(MSG.confirmEnable, { name: server.display_name, entity: tenantId })}
            </p>
            <ReasonField id={`${headingId}-toggle-reason`} value={reason} onChange={setReason} />
            {error && <ErrorNote message={error} />}
            <div className="flex flex-wrap gap-3">
              <Button type="button" variant={server.enabled ? "danger" : "primary"}
                disabled={!reasonOk(reason) || toggle.isPending} onClick={() => toggle.mutate()}>
                {toggle.isPending ? t(MSG.saving) : server.enabled ? t(MSG.yesDisable) : t(MSG.yesEnable)}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setToggling(false)}>{t(MSG.cancel)}</Button>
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
