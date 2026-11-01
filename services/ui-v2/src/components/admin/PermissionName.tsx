/**
 * Tên quyền (permission) cho người đọc: tên hiển thị trước, mã `permission_key` ở `title` và chỉ hiện
 * cạnh tên khi bật "Hiện mã" (cùng công tắc với vai trò, xem `RoleName`). Nhãn do backend trả
 * (`RbacPermission.label`); thiếu/rỗng ⇒ mã làm đẹp, KHÔNG để trống hay lộ mã thô.
 */
import { prettifyCode } from "@/lib/enumLabel";
import { useShowRoleCodes } from "@/lib/roleLabels";

export function permissionName(key: string, label?: string | null): string {
  return label?.trim() || prettifyCode(key);
}

export function PermissionName({ permKey, label }: { permKey: string; label?: string | null }) {
  const [shown] = useShowRoleCodes();
  return (
    <span title={permKey}>
      <span className="text-sm text-ink" data-i18n="user-content">{permissionName(permKey, label)}</span>
      {shown && <code className="mt-0.5 block font-mono text-xs text-muted">{permKey}</code>}
    </span>
  );
}
