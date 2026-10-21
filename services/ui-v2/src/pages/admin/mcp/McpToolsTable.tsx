/**
 * Bảng công cụ của MỘT máy chủ + danh sách công cụ chuỗi được dùng (`allow_tools`).
 *
 * Hai lớp quyền khác nhau, cùng một bảng vì admin quyết chúng cùng lúc:
 *   • nhãn đọc/ghi + mức uỷ quyền của từng công cụ (sửa qua `McpToolLabelForm`);
 *   • chuỗi đang chọn được dùng công cụ nào: "mọi công cụ trong danh mục"
 *     (`allow_tools = null`) hoặc "chỉ các công cụ được đánh dấu" (mảng; bỏ hết = chặn hết).
 * Danh sách cho phép lưu một lần cho cả máy chủ, kèm lý do (ghi kiểm toán).
 */
import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { AdminTable, CheckboxField } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import { EFFECTS_LABEL, LABEL_SOURCE_LABEL, mcpAdminApi, type McpServer, type McpTool } from "@/lib/mcpAdminApi";
import { McpToolLabelForm } from "./McpToolLabelForm";
import { mcpServersKey, ReasonField, reasonOk } from "./mcpShared";

function sameSet(a: string[] | null, b: string[] | null): boolean {
  if (a === null || b === null) return a === b;
  return a.length === b.length && [...a].sort().join("\u001f") === [...b].sort().join("\u001f");
}

function ToolCells({ tool }: { tool: McpTool }) {
  return (
    <>
      <td className="px-4 py-3 align-top">
        <p className="font-medium text-ink">{tool.tool_name}</p>
        <p className="font-mono text-xs text-muted">{tool.name}</p>
        {tool.description && <p className="mt-1 text-xs text-muted">{tool.description}</p>}
        {!tool.enabled && <p className="mt-1 text-xs text-status-warn">Không còn trên cổng MCP — đang tắt.</p>}
      </td>
      <td className="px-4 py-3 align-top">
        <Badge className={tool.effects === "write" ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok"}>
          {EFFECTS_LABEL[tool.effects]}
        </Badge>
      </td>
      <td className="px-4 py-3 align-top font-mono text-sm text-ink">{tool.delegation_level}</td>
      <td className="px-4 py-3 align-top text-xs">
        <span className={tool.label_source === "default" ? "text-status-warn" : "text-muted"}>
          {LABEL_SOURCE_LABEL[tool.label_source]}
        </span>
        {tool.override?.reason && <p className="mt-1 text-muted">“{tool.override.reason}” — {tool.override.by}</p>}
      </td>
    </>
  );
}

export function McpToolsTable({
  tenantId, server, onDone,
}: { tenantId: string; server: McpServer; onDone: (message: string) => void }) {
  const qc = useQueryClient();
  const sk = server.server_key;
  const [allow, setAllow] = useState<string[] | null>(server.allow_tools);
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState("");

  const saveAllow = useMutation({
    mutationFn: () => mcpAdminApi.setAllowTools(sk, { tenant_id: tenantId, tools: allow, reason: reason.trim() }),
    onMutate: () => setError(""),
    onSuccess: (r) => {
      setReason("");
      qc.invalidateQueries({ queryKey: mcpServersKey(tenantId) });
      onDone(r.allow_tools === null
        ? `Chuỗi ${tenantId} được dùng mọi công cụ của “${server.display_name}”.`
        : `Chuỗi ${tenantId} được dùng ${r.allow_tools.length} công cụ của “${server.display_name}”.`);
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được danh sách cho phép.")),
  });

  if (server.tools.length === 0) {
    return <p className="text-sm text-muted">Chưa có công cụ nào — bấm “Làm mới danh mục” để lấy từ cổng MCP.</p>;
  }

  const narrowed = allow !== null;
  const toggle = (tool: string, on: boolean) =>
    setAllow((cur) => (cur === null ? cur : on ? [...cur, tool] : cur.filter((t) => t !== tool)));
  const dirty = !sameSet(allow, server.allow_tools);

  return (
    <div className="flex flex-col gap-3">
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-semibold text-ink">Chuỗi {tenantId} được dùng</legend>
        <CheckboxField
          id={`mcp-narrow-${sk}`}
          label="Chỉ các công cụ được đánh dấu bên dưới"
          hint="Bỏ chọn ⇒ được dùng mọi công cụ trong danh mục của máy chủ này."
          checked={narrowed}
          onChange={(e) => setAllow(e.target.checked ? server.tools.map((t) => t.tool_name) : null)}
        />
      </fieldset>

      <AdminTable caption={`Công cụ của máy chủ ${server.display_name}`} columns={["Cho phép", "Công cụ", "Loại", "Mức", "Nguồn nhãn", ""]} minWidth="56rem">
        {server.tools.map((t) => (
          <FragmentRow key={t.tool_name} colSpan={6} editing={editing === t.tool_name} form={
            <McpToolLabelForm tenantId={tenantId} tool={t} onCancel={() => setEditing(null)}
              onDone={(m) => { setEditing(null); onDone(m); }} />
          }>
            <td className="px-4 py-3 align-top">
              <input
                type="checkbox"
                aria-label={`Cho phép ${t.tool_name}`}
                className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
                checked={!narrowed || (allow ?? []).includes(t.tool_name)}
                disabled={!narrowed}
                onChange={(e) => toggle(t.tool_name, e.target.checked)}
              />
            </td>
            <ToolCells tool={t} />
            <td className="px-4 py-3 align-top">
              <Button type="button" variant="ghost" aria-label={`Chỉnh nhãn ${t.tool_name}`}
                onClick={() => setEditing(editing === t.tool_name ? null : t.tool_name)}>
                Chỉnh nhãn
              </Button>
            </td>
          </FragmentRow>
        ))}
      </AdminTable>

      {dirty && (
        <div className="flex flex-col gap-3 rounded-xl border border-line bg-card-2 p-4">
          {narrowed && allow?.length === 0 && (
            <p className="text-sm text-status-warn">Không chọn công cụ nào ⇒ chuỗi này bị chặn mọi công cụ của máy chủ.</p>
          )}
          <ReasonField id={`mcp-allow-reason-${sk}`} value={reason} onChange={setReason} />
          {error && <ErrorNote message={error} />}
          <div className="flex flex-wrap gap-3">
            <Button type="button" disabled={!reasonOk(reason) || saveAllow.isPending} onClick={() => saveAllow.mutate()}>
              {saveAllow.isPending ? "Đang lưu…" : "Lưu danh sách cho phép"}
            </Button>
            <Button type="button" variant="ghost" onClick={() => { setAllow(server.allow_tools); setError(""); }}>Bỏ thay đổi</Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Một dòng công cụ + (khi đang sửa) một dòng form ngay dưới. */
function FragmentRow({
  children, editing, form, colSpan,
}: { children: ReactNode; editing: boolean; form: ReactNode; colSpan: number }) {
  return (
    <>
      <tr className="border-t border-line">{children}</tr>
      {editing && (
        <tr className="bg-card-2">
          <td colSpan={colSpan} className="px-4 py-4">{form}</td>
        </tr>
      )}
    </>
  );
}
