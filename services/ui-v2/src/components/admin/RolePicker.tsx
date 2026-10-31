/**
 * Bộ chọn vai trò nhiều-giá-trị, dùng chung cho màn Người dùng (vai trò của một
 * người) và màn Quyền theo vai trò (vai trò được phép của một permission).
 *
 * Danh mục vai trò là ĐÓNG và do code backend định nghĩa (`auth.VALID_ROLES`,
 * đọc qua `GET /admin/roles`) — FE không bao giờ tự bịa thêm vai trò.
 *
 * `fieldset`/`legend` thay vì `div` + text: trình đọc màn hình đọc được "nhóm
 * ô chọn vai trò nào" khi di chuyển giữa các checkbox.
 */
import { CheckboxField } from "@/components/admin/adminUi";
import { RoleName } from "@/components/admin/RoleName";
import { t } from "@/lib/i18n";
import { USERS_MSG as M } from "@/components/admin/usersRbac.messages";

export function RolePicker({
  idPrefix, legend, roles, selected, onToggle, disabled = false,
}: {
  /** Tiền tố id để nhiều bộ chọn trên cùng trang không trùng id. */
  idPrefix: string;
  legend: string;
  roles: string[];
  selected: string[];
  onToggle: (role: string, checked: boolean) => void;
  disabled?: boolean;
}) {
  if (roles.length === 0) {
    return <p className="text-sm text-muted">{t(M.rolesUnavailable)}</p>;
  }
  return (
    <fieldset className="flex flex-col gap-2" disabled={disabled}>
      <legend className="text-sm font-medium text-ink">{legend}</legend>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {roles.map((role) => (
          <CheckboxField
            key={role}
            id={`${idPrefix}-${role}`}
            label={<RoleName code={role} />}
            checked={selected.includes(role)}
            onChange={(e) => onToggle(role, e.target.checked)}
          />
        ))}
      </div>
    </fieldset>
  );
}
