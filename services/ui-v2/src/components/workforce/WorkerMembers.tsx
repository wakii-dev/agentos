/**
 * Thành viên của một nhân viên số — mảng trong hồ sơ `/workforce/:workerId`
 * (spec v3-teach-byot O-3, phần giao diện).
 *
 * Vì sao cần: trong v3 ai được chạy quy trình của một nhân viên số là **dữ liệu**
 * (`worker_members`), không phải role chung của cả pháp nhân. Màn này là chỗ quản
 * lý giao việc đó: thêm một **người**, hoặc giao cho cả một **bộ phận**, với vai
 * trò quản lý / người dùng / người duyệt. Backend là cổng quyết định quyền
 * (`/workers/{id}/members`); màn này chỉ là bề mặt sửa dữ liệu đó.
 *
 * Fail-loud, không đoán: không đọc được danh sách thì nói rõ đọc không được
 * (kèm chữ của backend) chứ KHÔNG hiện "chưa có thành viên" — hai chuyện đó khác
 * nhau, và hiểu nhầm ở đây là hiểu nhầm về quyền.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Trash2, UserPlus, Users } from "lucide-react";
import { Modal } from "@/components/sessions/Modal";
import { Badge, Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { t, tNode } from "@/lib/i18n";
import { teachErrorMessage } from "@/lib/teachErrors";
import {
  KIND_LABELS, MEMBERS_MSG as MSG, ROLE_HINTS, ROLE_LABELS,
} from "@/components/workforce/WorkerMembers.messages";
import {
  workerMembersApi, type MemberKind, type MemberRole, type WorkerMember,
} from "@/lib/workforceApi";

/** Nhãn vai trò đã dịch; vai trò lạ ⇒ hiện mã thô. */
const roleLabel = (r: MemberRole): string => (ROLE_LABELS[r] ? t(ROLE_LABELS[r]) : r);

const ROLE_TONE: Record<MemberRole, string> = {
  owner: "bg-accent/10 text-accent",
  user: "bg-line-soft text-muted",
  approver: "bg-status-info-bg text-accent",
};

export function WorkerMembers({ workerId }: { workerId: string }) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<MemberKind>("user");
  const [ref, setRef] = useState("");
  const [role, setRole] = useState<MemberRole>("user");
  // Thu hồi là thao tác mất quyền ngay ⇒ hỏi lại trước (TD-0532), không bấm-là-xoá.
  const [pendingRevoke, setPendingRevoke] = useState<WorkerMember | null>(null);

  const membersKey = ["workers", workerId, "members"];
  const members = useQuery({
    queryKey: membersKey,
    queryFn: () => workerMembersApi.list(workerId),
    enabled: workerId !== "",
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: membersKey });

  const add = useMutation({
    mutationFn: () =>
      workerMembersApi.add(workerId, { member_kind: kind, member_ref: ref.trim(), role }),
    onSuccess: () => {
      setRef("");
      void invalidate();
    },
  });

  const revoke = useMutation({
    mutationFn: (member: WorkerMember) => workerMembersApi.revoke(workerId, member.id),
    onSuccess: () => {
      setPendingRevoke(null);
      void invalidate();
    },
  });

  const rows = members.data?.members ?? [];
  // Quyền sửa do BACKEND quyết định (`can_manage`). Không có quyền ⇒ ẩn biểu mẫu
  // thay vì cho bấm rồi nhận 403 — nhưng backend vẫn là cổng thật.
  const canManage = members.data?.canManage ?? false;
  const canAdd = canManage && ref.trim() !== "" && !add.isPending;

  return (
    <Card>
      <header className="flex items-center gap-2">
        <Users className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
        {!members.isError && (
          <span className="ml-auto text-xs text-muted">{t(MSG.count, { n: rows.length })}</span>
        )}
      </header>
      <p className="mt-1 text-sm leading-6 text-muted">
        {t(MSG.intro)}
      </p>

      {members.isLoading && <div className="mt-4"><Spinner label={t(MSG.loading)} /></div>}
      {members.isError && (
        <div className="mt-4">
          <ErrorNote
            message={teachErrorMessage(members.error, t(MSG.loadError))}
          />
        </div>
      )}

      {!members.isLoading && !members.isError && rows.length === 0 && (
        <p className="mt-4 rounded-xl border border-dashed border-line bg-card-2 px-4 py-3 text-sm leading-6 text-muted">
          {t(MSG.empty)}
        </p>
      )}

      {rows.length > 0 && (
        <ul className="mt-4 flex flex-col gap-2">
          {rows.map((member) => (
            <li
              key={member.id}
              className="flex items-center gap-3 rounded-xl border border-line bg-card-2 px-3 py-2"
            >
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                {member.member_kind === "org_unit"
                  ? <Building2 className="h-4 w-4" aria-hidden="true" />
                  : <Users className="h-4 w-4" aria-hidden="true" />}
              </span>
              <div className="min-w-0 flex-1">
                {/* `member_label` là chuỗi hiển thị do backend giải (bộ phận → tên
                    tiếng Việt). Không render `member_ref` thô cho người dùng. */}
                <p className="truncate text-sm font-medium text-ink" data-i18n="user-content">
                  {member.member_label || member.member_ref}
                </p>
                <p className="truncate text-xs text-muted">
                  {KIND_LABELS[member.member_kind] ? t(KIND_LABELS[member.member_kind]) : member.member_kind}
                  {member.granted_by ? t(MSG.grantedBy, { who: member.granted_by }) : ""}
                  {member.granted_at ? ` · ${fmtDateTime(member.granted_at)}` : ""}
                </p>
              </div>
              <Badge className={`shrink-0 ${ROLE_TONE[member.role] ?? "bg-line-soft text-muted"}`}>
                {roleLabel(member.role)}
              </Badge>
              {canManage && (
                <button
                  type="button"
                  aria-label={t(MSG.revokeAria, { role: roleLabel(member.role), name: member.member_label || member.member_ref })}
                  disabled={revoke.isPending}
                  onClick={() => { revoke.reset(); setPendingRevoke(member); }}
                  className="shrink-0 rounded-lg p-1.5 text-muted transition hover:bg-status-err-bg hover:text-status-err disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {pendingRevoke && (
        <Modal
          open
          onClose={() => setPendingRevoke(null)}
          title={t(MSG.revokeTitle)}
          footer={
            <>
              {revoke.isPending && <Spinner label={t(MSG.revoking)} />}
              <Button variant="ghost" onClick={() => setPendingRevoke(null)} disabled={revoke.isPending}>
                {t(MSG.cancel)}
              </Button>
              <Button variant="danger" onClick={() => revoke.mutate(pendingRevoke)} disabled={revoke.isPending}>
                {t(MSG.revoke)}
              </Button>
            </>
          }
        >
          <p className="text-sm leading-6 text-muted">
            {tNode(MSG.revokeText, {
              role: roleLabel(pendingRevoke.role),
              name: pendingRevoke.member_label || pendingRevoke.member_ref,
              b: (chunks) => <strong className="font-semibold text-ink">{chunks}</strong>,
            })}
          </p>
          {revoke.isError && (
            <div className="mt-3">
              <ErrorNote message={teachErrorMessage(revoke.error, t(MSG.revokeError))} />
            </div>
          )}
        </Modal>
      )}

      {!members.isLoading && !members.isError && !canManage && (
        <p className="mt-4 text-xs leading-5 text-muted">
          {t(MSG.readOnly)}
        </p>
      )}

      {canManage && (
      <form
        className="mt-5 flex flex-col gap-4 border-t border-line-soft pt-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (canAdd) add.mutate();
        }}
      >
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-ink">{t(MSG.assignTo)}</legend>
          <div className="flex gap-5">
            {(Object.keys(KIND_LABELS) as MemberKind[]).map((value) => (
              <label key={value} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
                <input
                  type="radio"
                  name="member-kind"
                  checked={kind === value}
                  onChange={() => setKind(value)}
                  className="accent-accent"
                />
                {t(KIND_LABELS[value])}
              </label>
            ))}
          </div>
        </fieldset>

        <Field
          id="member-ref"
          label={kind === "user" ? t(MSG.userRefLabel) : t(MSG.unitRefLabel)}
          hint={kind === "user"
            ? t(MSG.userRefHint)
            : t(MSG.unitRefHint)}
        >
          <TextInput
            id="member-ref"
            value={ref}
            onChange={(event) => setRef(event.target.value)}
            placeholder={kind === "user" ? "finance.lead" : "finance-reconciliation"}
          />
        </Field>

        <Field id="member-role" label={t(MSG.roleLabel)} hint={t(ROLE_HINTS[role])}>
          <select
            id="member-role"
            value={role}
            onChange={(event) => setRole(event.target.value as MemberRole)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {(Object.keys(ROLE_LABELS) as MemberRole[]).map((value) => (
              <option key={value} value={value}>{t(ROLE_LABELS[value])}</option>
            ))}
          </select>
        </Field>

        {add.isError && (
          <ErrorNote message={teachErrorMessage(add.error, t(MSG.addError))} />
        )}

        <div className="flex items-center gap-3">
          <Button type="submit" disabled={!canAdd}>
            <UserPlus className="h-4 w-4" aria-hidden="true" /> {t(MSG.assign)}
          </Button>
          {add.isPending && <Spinner label={t(MSG.assigning)} />}
        </div>
      </form>
      )}
    </Card>
  );
}
