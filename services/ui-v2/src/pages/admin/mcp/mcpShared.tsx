/**
 * Mảnh dùng chung của màn "Kết nối hệ thống" (R-12): khoá query + ô "Lý do".
 *
 * Mọi thao tác ghi trên danh mục MCP đều bắt buộc có lý do (backend ghi kiểm toán
 * `admin.mcp.*` kèm lý do, và từ chối < 5 ký tự). Ô này lặp ở 4 form ⇒ tách một
 * chỗ (rules §6.4 DRY). Chỉ trình bày — không gọi API.
 */
import { Field, TextInput } from "@/components/ui";
import { MIN_REASON } from "@/lib/mcpAdminApi";

/** Khoá TanStack Query của danh sách máy chủ một chuỗi — mọi mutation invalidate khoá này. */
export function mcpServersKey(tenantId: string) {
  return ["admin", "mcp", "servers", tenantId] as const;
}

export function reasonOk(reason: string): boolean {
  return reason.trim().length >= MIN_REASON;
}

export function ReasonField({
  id, value, onChange, label = "Lý do (ghi vào nhật ký kiểm toán)",
}: { id: string; value: string; onChange: (v: string) => void; label?: string }) {
  return (
    <Field label={label} id={id} hint={`Tối thiểu ${MIN_REASON} ký tự.`}>
      <TextInput id={id} value={value} onChange={(e) => onChange(e.target.value)} maxLength={500} />
    </Field>
  );
}
