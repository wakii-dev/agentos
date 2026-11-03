/**
 * Bảng công cụ của MỘT máy chủ + danh sách công cụ chuỗi được dùng (`allow_tools`).
 *
 * Hai lớp quyền khác nhau, cùng một bảng vì admin quyết chúng cùng lúc:
 *   • nhãn đọc/ghi + mức uỷ quyền của từng công cụ (sửa qua `McpToolLabelForm`);
 *   • chuỗi đang chọn được dùng công cụ nào: "mọi công cụ trong danh mục"
 *     (`allow_tools = null`) hoặc "chỉ các công cụ được đánh dấu" (mảng; bỏ hết = chặn hết).
 * Danh sách cho phép lưu một lần cho cả máy chủ, kèm lý do (ghi kiểm toán).
 */
import { defineMessages, t } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";
import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { AdminTable, CheckboxField } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import { EFFECTS_LABEL, LABEL_SOURCE_LABEL, mcpAdminApi, type McpServer, type McpTool } from "@/lib/mcpAdminApi";
import { McpToolLabelForm } from "./McpToolLabelForm";
import { mcpServersKey, ReasonField, reasonOk } from "./mcpShared";

const MSG = defineMessages({
  gone: { id: "admin.mcp.tools.gone", defaultMessage: "Không còn trên cổng MCP — đang tắt.", description: "Ghi chú: công cụ không còn trên cổng nên đang tắt" },
  allowedAll: { id: "admin.mcp.tools.allowed-all", defaultMessage: "Chuỗi {entity} được dùng mọi công cụ của “{server}”.", description: "Thông báo sau khi lưu: pháp nhân được dùng mọi công cụ; {entity} = mã pháp nhân, {server} = tên máy chủ" },
  allowedSome: { id: "admin.mcp.tools.allowed-some", defaultMessage: "Chuỗi {entity} được dùng {count, plural, other {{count} công cụ}} của “{server}”.", description: "Thông báo sau khi lưu: pháp nhân được dùng một số công cụ; {count} = số công cụ" },
  saveError: { id: "admin.mcp.tools.save-error", defaultMessage: "Không lưu được danh sách cho phép.", description: "Lỗi chung khi lưu danh sách công cụ cho phép" },
  none: { id: "admin.mcp.tools.none", defaultMessage: "Chưa có công cụ nào — bấm “Làm mới danh mục” để lấy từ cổng MCP.", description: "Trạng thái rỗng bảng công cụ (tên nút trong ngoặc kép khớp nút Làm mới danh mục)" },
  legend: { id: "admin.mcp.tools.legend", defaultMessage: "Chuỗi {entity} được dùng", description: "Tiêu đề nhóm chọn công cụ pháp nhân được dùng; {entity} = mã pháp nhân" },
  narrow: { id: "admin.mcp.tools.narrow", defaultMessage: "Chỉ các công cụ được đánh dấu bên dưới", description: "Ô chọn: chỉ cho phép công cụ đã đánh dấu" },
  narrowHint: { id: "admin.mcp.tools.narrow-hint", defaultMessage: "Bỏ chọn ⇒ được dùng mọi công cụ trong danh mục của máy chủ này.", description: "Gợi ý ô chỉ cho phép công cụ đánh dấu" },
  caption: { id: "admin.mcp.tools.caption", defaultMessage: "Công cụ của máy chủ {server}", description: "Caption bảng công cụ; {server} = tên máy chủ" },
  colAllow: { id: "admin.mcp.tools.col-allow", defaultMessage: "Cho phép", description: "Cột bảng: cho phép" },
  colTool: { id: "admin.mcp.tools.col-tool", defaultMessage: "Công cụ", description: "Cột bảng: công cụ" },
  colType: { id: "admin.mcp.tools.col-type", defaultMessage: "Loại", description: "Cột bảng: loại thao tác" },
  colLevel: { id: "admin.mcp.tools.col-level", defaultMessage: "Mức", description: "Cột bảng: mức uỷ quyền" },
  colSource: { id: "admin.mcp.tools.col-source", defaultMessage: "Nguồn nhãn", description: "Cột bảng: nguồn nhãn" },
  allowAria: { id: "admin.mcp.tools.allow-aria", defaultMessage: "Cho phép {tool}", description: "aria-label ô cho phép một công cụ; {tool} = tên công cụ" },
  editAria: { id: "admin.mcp.tools.edit-aria", defaultMessage: "Chỉnh nhãn {tool}", description: "aria-label nút chỉnh nhãn; {tool} = tên công cụ" },
  edit: { id: "admin.mcp.tools.edit", defaultMessage: "Chỉnh nhãn", description: "Nút chỉnh nhãn công cụ" },
  blockAll: { id: "admin.mcp.tools.block-all", defaultMessage: "Không chọn công cụ nào ⇒ chuỗi này bị chặn mọi công cụ của máy chủ.", description: "Cảnh báo: bỏ hết công cụ là chặn mọi công cụ" },
  saving: { id: "admin.mcp.tools.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang gửi" },
  save: { id: "admin.mcp.tools.save", defaultMessage: "Lưu danh sách cho phép", description: "Nút lưu danh sách công cụ cho phép" },
  discard: { id: "admin.mcp.tools.discard", defaultMessage: "Bỏ thay đổi", description: "Nút bỏ thay đổi danh sách cho phép" },
});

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
        {tool.description && <p className="mt-1 text-xs text-muted" data-i18n="user-content">{tool.description}</p>}
        {!tool.enabled && <p className="mt-1 text-xs text-status-warn">{t(MSG.gone)}</p>}
      </td>
      <td className="px-4 py-3 align-top">
        <Badge className={tool.effects === "write" ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok"} title={enumTitle(tool.effects)}>
          {enumLabel(EFFECTS_LABEL, tool.effects, "EFFECTS_LABEL")}
        </Badge>
      </td>
      <td className="px-4 py-3 align-top font-mono text-sm text-ink">{tool.delegation_level}</td>
      <td className="px-4 py-3 align-top text-xs">
        <span className={tool.label_source === "default" ? "text-status-warn" : "text-muted"} title={enumTitle(tool.label_source)}>
          {enumLabel(LABEL_SOURCE_LABEL, tool.label_source, "LABEL_SOURCE_LABEL")}
        </span>
        {tool.override?.reason && <p className="mt-1 text-muted" data-i18n="user-content">“{tool.override.reason}” — {tool.override.by}</p>}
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
        ? t(MSG.allowedAll, { entity: tenantId, server: server.display_name })
        : t(MSG.allowedSome, { entity: tenantId, count: r.allow_tools.length, server: server.display_name }));
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  if (server.tools.length === 0) {
    return <p className="text-sm text-muted">{t(MSG.none)}</p>;
  }

  const narrowed = allow !== null;
  const toggle = (tool: string, on: boolean) =>
    setAllow((cur) => (cur === null ? cur : on ? [...cur, tool] : cur.filter((x) => x !== tool)));
  const dirty = !sameSet(allow, server.allow_tools);

  return (
    <div className="flex flex-col gap-3">
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-semibold text-ink">{t(MSG.legend, { entity: tenantId })}</legend>
        <CheckboxField
          id={`mcp-narrow-${sk}`}
          label={t(MSG.narrow)}
          hint={t(MSG.narrowHint)}
          checked={narrowed}
          onChange={(e) => setAllow(e.target.checked ? server.tools.map((x) => x.tool_name) : null)}
        />
      </fieldset>

      <AdminTable caption={t(MSG.caption, { server: server.display_name })} columns={[t(MSG.colAllow), t(MSG.colTool), t(MSG.colType), t(MSG.colLevel), t(MSG.colSource), ""]} minWidth="56rem">
        {server.tools.map((tl) => (
          <FragmentRow key={tl.tool_name} colSpan={6} editing={editing === tl.tool_name} form={
            <McpToolLabelForm tenantId={tenantId} tool={tl} onCancel={() => setEditing(null)}
              onDone={(m) => { setEditing(null); onDone(m); }} />
          }>
            <td className="px-4 py-3 align-top">
              <input
                type="checkbox"
                aria-label={t(MSG.allowAria, { tool: tl.tool_name })}
                className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
                checked={!narrowed || (allow ?? []).includes(tl.tool_name)}
                disabled={!narrowed}
                onChange={(e) => toggle(tl.tool_name, e.target.checked)}
              />
            </td>
            <ToolCells tool={tl} />
            <td className="px-4 py-3 align-top">
              <Button type="button" variant="ghost" aria-label={t(MSG.editAria, { tool: tl.tool_name })}
                onClick={() => setEditing(editing === tl.tool_name ? null : tl.tool_name)}>
                {t(MSG.edit)}
              </Button>
            </td>
          </FragmentRow>
        ))}
      </AdminTable>

      {dirty && (
        <div className="flex flex-col gap-3 rounded-xl border border-line bg-card-2 p-4">
          {narrowed && allow?.length === 0 && (
            <p className="text-sm text-status-warn">{t(MSG.blockAll)}</p>
          )}
          <ReasonField id={`mcp-allow-reason-${sk}`} value={reason} onChange={setReason} />
          {error && <ErrorNote message={error} />}
          <div className="flex flex-wrap gap-3">
            <Button type="button" disabled={!reasonOk(reason) || saveAllow.isPending} onClick={() => saveAllow.mutate()}>
              {saveAllow.isPending ? t(MSG.saving) : t(MSG.save)}
            </Button>
            <Button type="button" variant="ghost" onClick={() => { setAllow(server.allow_tools); setError(""); }}>{t(MSG.discard)}</Button>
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
