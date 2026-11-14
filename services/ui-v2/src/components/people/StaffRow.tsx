/**
 * Một dòng của "Nhân sự của phòng" (spec cross-tenant-staff R-2): người, vai trò thuộc phòng,
 * các đơn vị đang được làm việc (kèm nhãn nguồn — `migration` = chuyển từ PAT nhóm cũ, R-13) với
 * nút Gỡ, và ô cấp thêm một đơn vị. Chỉ trình bày + gọi callback; mutation ở trang.
 */
import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { activeGrants, type CrossTenantGrant, type DepartmentStaffPerson } from "@/lib/peopleApi";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  none: { id: "admin.people.row.none", defaultMessage: "Chỉ làm việc ở đơn vị gốc", description: "Người chưa được cấp đơn vị nào khác" },
  fromMigration: { id: "admin.people.row.from-migration", defaultMessage: "Chuyển từ PAT nhóm", description: "Nhãn nguồn: dòng quyền chuyển từ PAT nhóm tự tick trước đây" },
  revoke: { id: "admin.people.row.revoke", defaultMessage: "Gỡ {unit}", description: "Nút gỡ quyền làm việc ở một đơn vị; {unit} mã đơn vị" },
  revokeAria: { id: "admin.people.row.revoke-aria", defaultMessage: "Gỡ quyền làm việc ở {unit} của {person}", description: "aria-label nút gỡ; {unit} đơn vị, {person} tên đăng nhập" },
  pick: { id: "admin.people.row.pick", defaultMessage: "Đơn vị cấp thêm cho {person}", description: "aria-label ô chọn đơn vị cấp thêm; {person} tên đăng nhập" },
  pickPlaceholder: { id: "admin.people.row.pick-placeholder", defaultMessage: "Chọn đơn vị…", description: "Lựa chọn rỗng của ô chọn đơn vị" },
  grant: { id: "admin.people.row.grant", defaultMessage: "Cấp", description: "Nút cấp quyền làm việc ở đơn vị đã chọn" },
  grantAria: { id: "admin.people.row.grant-aria", defaultMessage: "Cấp quyền làm việc ở đơn vị đã chọn cho {person}", description: "aria-label nút cấp; {person} tên đăng nhập" },
  allGranted: { id: "admin.people.row.all-granted", defaultMessage: "Đã cấp mọi đơn vị", description: "Khi không còn đơn vị nào để cấp thêm" },
  usedAt: { id: "admin.people.row.used-at", defaultMessage: "{unit}: {when}", description: "Lần dùng gần nhất ở một đơn vị; {unit} mã đơn vị, {when} ngày giờ" },
  neverUsed: { id: "admin.people.row.never-used", defaultMessage: "{unit}: chưa dùng", description: "Quyền ở một đơn vị chưa được dùng lần nào; {unit} mã đơn vị" },
});

export function StaffRow({ person, selectable, busy, onGrant, onRevoke }: {
  person: DepartmentStaffPerson;
  selectable: string[];
  busy: boolean;
  onGrant: (person: DepartmentStaffPerson, tenant: string) => void;
  onRevoke: (person: DepartmentStaffPerson, grant: CrossTenantGrant) => void;
}) {
  const live = activeGrants(person);
  const remaining = selectable.filter((x) => !live.some((g) => g.target_tenant === x));
  const [pick, setPick] = useState("");
  const pickId = `grant-pick-${person.username}`;
  return (
    <tr className="border-t border-line align-top">
      <td className="px-4 py-3">
        <div className="font-medium text-ink" data-i18n="user-content">{person.name || person.username}</div>
        <div className="text-xs text-muted" data-i18n="user-content">{person.username}</div>
      </td>
      <td className="px-4 py-3">
        <div className="flex flex-wrap gap-1">
          {person.roles_in_scope.map((r) => <Badge key={r} className="bg-line-soft text-muted">{r}</Badge>)}
        </div>
      </td>
      <td className="px-4 py-3">
        {live.length === 0 && <span className="text-sm text-muted">{t(MSG.none)}</span>}
        <ul className="flex flex-col gap-2">
          {live.map((g) => (
            <li key={g.id} className="flex flex-wrap items-center gap-2">
              <Badge className="bg-status-ok-bg text-status-ok">{g.target_tenant}</Badge>
              {g.source === "migration" && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.fromMigration)}</Badge>}
              <Button type="button" variant="ghost" disabled={busy}
                aria-label={t(MSG.revokeAria, { unit: g.target_tenant, person: person.username })}
                onClick={() => onRevoke(person, g)}>
                {t(MSG.revoke, { unit: g.target_tenant })}
              </Button>
            </li>
          ))}
        </ul>
      </td>
      <td className="px-4 py-3 text-sm text-muted">
        {/* OQ-12: lần dùng gần nhất của từng quyền đang có hiệu lực (đọc từ nhật ký). */}
        <ul className="flex flex-col gap-2">
          {live.map((g) => (
            <li key={g.id}>
              {g.last_used_at
                ? t(MSG.usedAt, { unit: g.target_tenant, when: fmtDateTime(g.last_used_at) })
                : t(MSG.neverUsed, { unit: g.target_tenant })}
            </li>
          ))}
        </ul>
      </td>
      <td className="px-4 py-3">
        {remaining.length === 0 ? <span className="text-sm text-muted">{t(MSG.allGranted)}</span> : (
          <div className="flex items-center gap-2">
            <label htmlFor={pickId} className="sr-only">{t(MSG.pick, { person: person.username })}</label>
            <SelectInput id={pickId} value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">{t(MSG.pickPlaceholder)}</option>
              {remaining.map((x) => <option key={x} value={x}>{x}</option>)}
            </SelectInput>
            <Button type="button" disabled={!pick || busy}
              aria-label={t(MSG.grantAria, { person: person.username })}
              onClick={() => { onGrant(person, pick); setPick(""); }}>
              {t(MSG.grant)}
            </Button>
          </div>
        )}
      </td>
    </tr>
  );
}
