/**
 * Chỉnh nhãn đọc/ghi + mức uỷ quyền của MỘT công cụ (R-12, override có lý do).
 *
 * Vì sao cần: nhãn từ máy chủ MCP là dữ liệu không tin cậy, và công cụ KHÔNG khai
 * báo gì bị coi là GHI (an toàn trước). Quản trị viên xác nhận lại ở đây. Công cụ
 * ghi không được đặt dưới L3 (cổng duyệt) — các mức đó bị khoá trong ô chọn, và
 * backend vẫn là cổng kiểm cuối. "Trả về nhãn gốc" xoá override của quản trị.
 */
import { defineMessages, t } from "@/lib/i18n";
import { enumLabel } from "@/lib/enumLabel";
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  EFFECTS_LABEL, MCP_LEVELS, mcpAdminApi, WRITE_FLOOR, type McpEffects, type McpLevel, type McpTool,
} from "@/lib/mcpAdminApi";
import { mcpServersKey, ReasonField, reasonOk } from "./mcpShared";

const MSG = defineMessages({
  saved: { id: "admin.mcp.tools.label.saved", defaultMessage: "Đã đặt “{tool}”: {effects} · {level}.", description: "Thông báo sau khi chỉnh nhãn công cụ; {tool} = tên công cụ, {effects} = loại thao tác, {level} = mức uỷ quyền" },
  error: { id: "admin.mcp.tools.label.error", defaultMessage: "Không đổi được nhãn công cụ.", description: "Lỗi chung khi chỉnh nhãn công cụ" },
  aria: { id: "admin.mcp.tools.label.aria", defaultMessage: "Chỉnh nhãn {tool}", description: "aria-label form chỉnh nhãn; {tool} = tên công cụ" },
  effects: { id: "admin.mcp.tools.label.effects", defaultMessage: "Loại thao tác", description: "Nhãn ô loại thao tác (đọc/ghi)" },
  level: { id: "admin.mcp.tools.label.level", defaultMessage: "Mức uỷ quyền", description: "Nhãn ô mức uỷ quyền (L0–L5)" },
  floor: { id: "admin.mcp.tools.label.write-floor", defaultMessage: "Công cụ ghi tối thiểu {level} (cần duyệt).", description: "Gợi ý: công cụ ghi cần mức tối thiểu; {level} = mức sàn" },
  saving: { id: "admin.mcp.tools.label.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang gửi" },
  save: { id: "admin.mcp.tools.label.save", defaultMessage: "Lưu nhãn", description: "Nút lưu nhãn công cụ" },
  reset: { id: "admin.mcp.tools.label.reset", defaultMessage: "Trả về nhãn gốc", description: "Nút xoá chỉnh tay, trả về nhãn gốc" },
  cancel: { id: "admin.mcp.tools.label.cancel", defaultMessage: "Huỷ", description: "Nút huỷ chỉnh nhãn" },
});

const belowFloor = (l: McpLevel) => MCP_LEVELS.indexOf(l) < MCP_LEVELS.indexOf(WRITE_FLOOR);

export function McpToolLabelForm({
  tenantId, tool, onDone, onCancel,
}: { tenantId: string; tool: McpTool; onDone: (message: string) => void; onCancel: () => void }) {
  const qc = useQueryClient();
  const idp = `mcp-label-${tool.server_key}-${tool.tool_name}`.replace(/[^A-Za-z0-9_-]/g, "-");
  const [effects, setEffects] = useState<McpEffects>(tool.effects);
  const [level, setLevel] = useState<McpLevel>(tool.delegation_level);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  const save = useMutation({
    mutationFn: (clear: boolean) =>
      mcpAdminApi.setToolLabel(tool.server_key, tool.tool_name, clear
        ? { tenant_id: tenantId, reason: reason.trim(), clear: true }
        : { tenant_id: tenantId, effects, delegation_level: level, reason: reason.trim() }),
    onMutate: () => setError(""),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: mcpServersKey(tenantId) });
      onDone(t(MSG.saved, { tool: saved.tool_name, effects: enumLabel(EFFECTS_LABEL, saved.effects, "EFFECTS_LABEL"), level: saved.delegation_level }));
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.error))),
  });

  const changeEffects = (v: McpEffects) => {
    setEffects(v);
    if (v === "write" && belowFloor(level)) setLevel(WRITE_FLOOR);
  };
  const ready = reasonOk(reason) && !(effects === "write" && belowFloor(level));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) save.mutate(false);
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-3" aria-label={t(MSG.aria, { tool: tool.tool_name })}>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(MSG.effects)} id={`${idp}-effects`}>
          <SelectInput id={`${idp}-effects`} value={effects} onChange={(e) => changeEffects(e.target.value as McpEffects)}>
            <option value="read">{t(EFFECTS_LABEL.read)}</option>
            <option value="write">{t(EFFECTS_LABEL.write)}</option>
          </SelectInput>
        </Field>
        <Field label={t(MSG.level)} id={`${idp}-level`} hint={effects === "write" ? t(MSG.floor, { level: WRITE_FLOOR }) : undefined}>
          <SelectInput id={`${idp}-level`} value={level} onChange={(e) => setLevel(e.target.value as McpLevel)}>
            {MCP_LEVELS.map((l) => (
              <option key={l} value={l} disabled={effects === "write" && belowFloor(l)}>{l}</option>
            ))}
          </SelectInput>
        </Field>
      </div>
      <ReasonField id={`${idp}-reason`} value={reason} onChange={setReason} />
      {error && <ErrorNote message={error} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!ready || save.isPending}>{save.isPending ? t(MSG.saving) : t(MSG.save)}</Button>
        {tool.override && (
          <Button type="button" variant="ghost" disabled={!reasonOk(reason) || save.isPending} onClick={() => save.mutate(true)}>
            {t(MSG.reset)}
          </Button>
        )}
        <Button type="button" variant="ghost" onClick={onCancel}>{t(MSG.cancel)}</Button>
      </div>
    </form>
  );
}
