/**
 * Hiển thị vai trò dùng chung (xem `lib/roleLabels.ts`): tên hiển thị + `title` = mã gốc; công tắc
 * "Hiện mã" (bàn phím + cảm ứng, `aria-pressed`) chuyển cả ứng dụng sang kiểu tên + mã monospace.
 */
import { Fragment, type ReactNode } from "react";
import {
  describeRole, roleCodesToggleHint, roleCodesToggleText, roleSystemGroupLabel, splitRoles,
  useShowRoleCodes,
} from "@/lib/roleLabels";

export function RoleCodeToggle() {
  const [shown, setShown] = useShowRoleCodes();
  return (
    <button
      type="button"
      aria-pressed={shown}
      aria-label={roleCodesToggleHint()}
      title={roleCodesToggleHint()}
      onClick={() => setShown(!shown)}
      className="rounded-lg border border-line px-2 py-1 text-xs text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent aria-pressed:bg-card-2 aria-pressed:text-ink"
    >
      {roleCodesToggleText()}
    </button>
  );
}

/** Một vai trò: tên hiển thị (+ mã monospace khi bật "Hiện mã"). */
export function RoleName({ code }: { code: string }) {
  const [shown] = useShowRoleCodes();
  const info = describeRole(code);
  return (
    <span title={code}>
      {info.label}
      {shown && <code className="ml-1 font-mono text-xs text-muted">{code}</code>}
    </span>
  );
}

/** Danh sách vai trò: nghiệp vụ trước, vai trò kỹ thuật của IdP gom thành MỘT mục trung tính. */
export function RoleNames({ roles, empty }: { roles: readonly string[] | null | undefined; empty?: ReactNode }) {
  const [shown] = useShowRoleCodes();
  const { business, system } = splitRoles(roles);
  if (business.length === 0 && system.length === 0) return <>{empty ?? "—"}</>;
  const items: ReactNode[] = business.map((r) => <RoleName key={r.code} code={r.code} />);
  if (system.length > 0) {
    items.push(
      <span key="__system" title={system.join(", ")} className="text-muted">
        {roleSystemGroupLabel()}
        {shown && <code className="ml-1 font-mono text-xs">{system.join(", ")}</code>}
      </span>,
    );
  }
  return (
    <>
      {items.map((node, i) => (
        <Fragment key={i}>{i > 0 && ", "}{node}</Fragment>
      ))}
    </>
  );
}
