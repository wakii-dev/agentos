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
import { teachErrorMessage } from "@/lib/teachErrors";
import {
  workerMembersApi, type MemberKind, type MemberRole, type WorkerMember,
} from "@/lib/workforceApi";

const ROLE_LABELS: Record<MemberRole, string> = {
  owner: "Quản lý",
  user: "Người dùng",
  approver: "Người duyệt",
};

const ROLE_HINTS: Record<MemberRole, string> = {
  owner: "Sửa được hồ sơ và danh sách thành viên.",
  user: "Chạy được các quy trình của nhân viên số này.",
  approver: "Nhận phiếu duyệt của các bước cần duyệt.",
};

const KIND_LABELS: Record<MemberKind, string> = {
  user: "Người",
  org_unit: "Bộ phận",
};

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
        <h2 className="text-base font-semibold text-ink">Người được giao</h2>
        {!members.isError && (
          <span className="ml-auto text-xs text-muted">{rows.length} thành viên</span>
        )}
      </header>
      <p className="mt-1 text-sm leading-6 text-muted">
        Chỉ người được giao mới thấy và chạy được quy trình của nhân viên số này.
      </p>

      {members.isLoading && <div className="mt-4"><Spinner label="Đang tải danh sách người được giao…" /></div>}
      {members.isError && (
        <div className="mt-4">
          <ErrorNote
            message={teachErrorMessage(members.error, "Không đọc được danh sách người được giao.")}
          />
        </div>
      )}

      {!members.isLoading && !members.isError && rows.length === 0 && (
        <p className="mt-4 rounded-xl border border-dashed border-line bg-card-2 px-4 py-3 text-sm leading-6 text-muted">
          Chưa giao cho ai. Thêm người hoặc bộ phận bên dưới.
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
                <p className="truncate text-sm font-medium text-ink">
                  {member.member_label || member.member_ref}
                </p>
                <p className="truncate text-xs text-muted">
                  {KIND_LABELS[member.member_kind] ?? member.member_kind}
                  {member.granted_by ? ` · do ${member.granted_by} giao` : ""}
                  {member.granted_at ? ` · ${fmtDateTime(member.granted_at)}` : ""}
                </p>
              </div>
              <Badge className={`shrink-0 ${ROLE_TONE[member.role] ?? "bg-line-soft text-muted"}`}>
                {ROLE_LABELS[member.role] ?? member.role}
              </Badge>
              {canManage && (
                <button
                  type="button"
                  aria-label={`Thu hồi ${ROLE_LABELS[member.role] ?? member.role} của ${member.member_label || member.member_ref}`}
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
          title="Thu hồi quyền"
          footer={
            <>
              {revoke.isPending && <Spinner label="Đang thu hồi…" />}
              <Button variant="ghost" onClick={() => setPendingRevoke(null)} disabled={revoke.isPending}>
                Huỷ
              </Button>
              <Button variant="danger" onClick={() => revoke.mutate(pendingRevoke)} disabled={revoke.isPending}>
                Thu hồi
              </Button>
            </>
          }
        >
          <p className="text-sm leading-6 text-muted">
            Thu hồi vai trò {ROLE_LABELS[pendingRevoke.role] ?? pendingRevoke.role} của{" "}
            <strong className="font-semibold text-ink">
              {pendingRevoke.member_label || pendingRevoke.member_ref}
            </strong>
            ? Quyền mất ngay; muốn cấp lại thì giao việc lần nữa.
          </p>
          {revoke.isError && (
            <div className="mt-3">
              <ErrorNote message={teachErrorMessage(revoke.error, "Không thu hồi được quyền của thành viên này.")} />
            </div>
          )}
        </Modal>
      )}

      {!members.isLoading && !members.isError && !canManage && (
        <p className="mt-4 text-xs leading-5 text-muted">
          Bạn chỉ có quyền xem danh sách này. Liên hệ người quản lý nhân viên số để thay đổi.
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
          <legend className="text-sm font-medium text-ink">Giao cho</legend>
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
                {KIND_LABELS[value]}
              </label>
            ))}
          </div>
        </fieldset>

        <Field
          id="member-ref"
          label={kind === "user" ? "Tài khoản người dùng" : "Mã bộ phận"}
          hint={kind === "user"
            ? "Tên đăng nhập trong hệ thống, ví dụ: finance.lead"
            : "Mã bộ phận trong sơ đồ tổ chức, ví dụ: finance-reconciliation"}
        >
          <TextInput
            id="member-ref"
            value={ref}
            onChange={(event) => setRef(event.target.value)}
            placeholder={kind === "user" ? "finance.lead" : "finance-reconciliation"}
          />
        </Field>

        <Field id="member-role" label="Vai trò" hint={ROLE_HINTS[role]}>
          <select
            id="member-role"
            value={role}
            onChange={(event) => setRole(event.target.value as MemberRole)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {(Object.keys(ROLE_LABELS) as MemberRole[]).map((value) => (
              <option key={value} value={value}>{ROLE_LABELS[value]}</option>
            ))}
          </select>
        </Field>

        {add.isError && (
          <ErrorNote message={teachErrorMessage(add.error, "Không giao được cho thành viên này.")} />
        )}

        <div className="flex items-center gap-3">
          <Button type="submit" disabled={!canAdd}>
            <UserPlus className="h-4 w-4" aria-hidden="true" /> Giao việc
          </Button>
          {add.isPending && <Spinner label="Đang giao…" />}
        </div>
      </form>
      )}
    </Card>
  );
}
