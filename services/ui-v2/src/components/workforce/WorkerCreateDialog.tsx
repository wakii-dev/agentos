/**
 * Hộp "Tạo nhân viên số" — `POST /workers` (spec v3-overnight-fe-device R-3).
 *
 * Dùng lại `components/sessions/Modal` — overlay DUY NHẤT của ui-v2 đã có
 * focus-trap + Esc + `aria-modal` (rules.md §3.7 P1); không dựng overlay thứ hai.
 *
 * **Biểu mẫu thân thiện trước:** ba thứ người dùng thật sự nghĩ tới (tên, bộ phận,
 * chức danh) ở ngoài; những thứ kỹ thuật/có mặc định an toàn (phạm vi chia sẻ, nơi
 * làm việc, người quản lý) nằm trong phần "Thiết lập nâng cao" đóng sẵn.
 *
 * Bộ phận + chức danh lấy từ `GET /workforce/org-chart` (cùng queryKey
 * `["workforce","org-chart"]` với hồ sơ và sơ đồ tổ chức ⇒ không gọi trùng). KHÔNG
 * mint endpoint mới cho mục đích này.
 *
 * Mức uỷ quyền KHÔNG có trong biểu mẫu: nó dẫn xuất từ chức danh
 * (`roster_store._delegation_for`) — hộp này chỉ NÓI RÕ mức sẽ nhận được, để người
 * tạo biết trước là nhân viên số có cần người duyệt hay không.
 */
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { Modal } from "@/components/sessions/Modal";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { flattenOrgUnitOptions, jobRoleOptions } from "@/components/workforce/orgChartModel";
import {
  delegationLabel, VISIBILITY_LABELS, WORKER_NAME_MAX, type Worker, type WorkerCreateBody,
  workforceApi, workforceErrorMessage, WORKPLACE_LABELS,
} from "@/lib/workforceApi";

const MSG = defineMessages({
  title: { id: "work.workforce.create.title", defaultMessage: "Tạo nhân viên số", description: "Tiêu đề hộp tạo nhân viên số" },
  nameLabel: { id: "work.workforce.create.name-label", defaultMessage: "Tên nhân viên số", description: "Nhãn ô tên nhân viên số" },
  nameHint: { id: "work.workforce.create.name-hint", defaultMessage: "Tên để mọi người gọi, ví dụ: An Kế. Tối đa {max} ký tự.", description: "Gợi ý ô tên; {max} = số ký tự tối đa; An Kế là tên ví dụ" },
  namePlaceholder: { id: "work.workforce.create.name-placeholder", defaultMessage: "An Kế", description: "Tên ví dụ trong ô tên nhân viên số" },
  loadingOrg: { id: "work.workforce.create.loading-org", defaultMessage: "Đang tải sơ đồ tổ chức…", description: "Spinner khi tải sơ đồ tổ chức" },
  orgError: { id: "work.workforce.create.org-error", defaultMessage: "Không tải được sơ đồ tổ chức — vẫn tạo được nhưng chưa gán bộ phận/chức danh.", description: "Lỗi tải sơ đồ tổ chức trong hộp tạo" },
  unitLabel: { id: "work.workforce.create.unit-label", defaultMessage: "Bộ phận", description: "Nhãn ô chọn bộ phận" },
  unitHint: { id: "work.workforce.create.unit-hint", defaultMessage: "Để trống nếu chưa biết — gán sau cũng được.", description: "Gợi ý ô chọn bộ phận" },
  noUnit: { id: "work.workforce.create.no-unit", defaultMessage: "Chưa gán bộ phận", description: "Lựa chọn không gán bộ phận" },
  roleLabel: { id: "work.workforce.create.role-label", defaultMessage: "Chức danh", description: "Nhãn ô chọn chức danh" },
  roleHintPicked: { id: "work.workforce.create.role-hint-picked", defaultMessage: "Kỹ năng và mức uỷ quyền theo chức danh này: {level}.", description: "Gợi ý khi đã chọn chức danh; {level} = nhãn cấp uỷ quyền" },
  roleHint: { id: "work.workforce.create.role-hint", defaultMessage: "Chức danh quyết định kỹ năng và mức uỷ quyền. Để trống thì gán sau.", description: "Gợi ý ô chọn chức danh khi chưa chọn" },
  noRole: { id: "work.workforce.create.no-role", defaultMessage: "Chưa gán chức danh", description: "Lựa chọn không gán chức danh" },
  advanced: { id: "work.workforce.create.advanced", defaultMessage: "Thiết lập nâng cao", description: "Tiêu đề phần thiết lập nâng cao (đóng sẵn)" },
  visLabel: { id: "work.workforce.create.visibility-label", defaultMessage: "Phạm vi chia sẻ", description: "Nhãn ô phạm vi chia sẻ" },
  visHint: { id: "work.workforce.create.visibility-hint", defaultMessage: "Mặc định chỉ bạn thấy. Chia sẻ rộng hơn cần quyền công bố ({perm}).", description: "Gợi ý ô phạm vi chia sẻ; {perm} = mã quyền workers.publish" },
  wpLabel: { id: "work.workforce.create.workplace-label", defaultMessage: "Nơi làm việc", description: "Nhãn ô nơi làm việc" },
  wpHint: { id: "work.workforce.create.workplace-hint", defaultMessage: "Chạy trên máy chủ nền tảng, hay trên máy của người dùng.", description: "Gợi ý ô nơi làm việc" },
  managerLabel: { id: "work.workforce.create.manager-label", defaultMessage: "Người quản lý", description: "Nhãn ô người quản lý" },
  managerHint: { id: "work.workforce.create.manager-hint", defaultMessage: "Tên đăng nhập trong hệ thống, ví dụ: finance.head. Người quản lý cũng sửa được nhân viên số này.", description: "Gợi ý ô người quản lý; finance.head là tên đăng nhập ví dụ" },
  createError: { id: "work.workforce.create.error", defaultMessage: "Không tạo được nhân viên số.", description: "Lỗi khi tạo nhân viên số thất bại" },
  creating: { id: "work.workforce.create.creating", defaultMessage: "Đang tạo…", description: "Spinner khi đang tạo" },
  cancel: { id: "work.workforce.create.cancel", defaultMessage: "Huỷ", description: "Nút huỷ hộp tạo" },
  submit: { id: "work.workforce.create.submit", defaultMessage: "Tạo", description: "Nút tạo nhân viên số" },
});

const SELECT_CLASS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function WorkerCreateDialog({
  onClose, onCreated,
}: {
  onClose: () => void;
  /** Trang gọi dùng để nạp lại danh sách + báo đã tạo (trang sở hữu phân trang). */
  onCreated: (worker: Worker) => void;
}) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [orgUnitId, setOrgUnitId] = useState("");
  const [jobRoleId, setJobRoleId] = useState("");
  // Mặc định trùng mặc định của backend (`WorkerCreateBody`): riêng tôi + máy chủ.
  const [visibility, setVisibility] = useState("personal");
  const [workplace, setWorkplace] = useState("cluster");
  const [managerSub, setManagerSub] = useState("");

  const orgChart = useQuery({
    queryKey: ["workforce", "org-chart"],
    queryFn: () => workforceApi.getOrgChart(),
    staleTime: 5 * 60 * 1000,
  });

  // `?? []` sinh mảng mới mỗi lần render ⇒ phải memo trước khi làm khoá của memo khác.
  const tree = useMemo(() => orgChart.data ?? [], [orgChart.data]);
  const units = useMemo(() => flattenOrgUnitOptions(tree), [tree]);
  const roles = useMemo(() => jobRoleOptions(tree, orgUnitId || null), [tree, orgUnitId]);
  const pickedRole = roles.find((r) => r.job_role_id === jobRoleId);

  const create = useMutation({
    mutationFn: () => {
      // Chỉ gửi khoá có giá trị: backend `extra="forbid"` và "" không phải là
      // "không chọn" — gửi "" cho `org_unit_id` sẽ thành 422 unknown org_unit.
      const body: WorkerCreateBody = { display_name: name.trim(), visibility, workplace };
      if (orgUnitId) body.org_unit_id = orgUnitId;
      if (jobRoleId) body.job_role_id = jobRoleId;
      if (managerSub.trim()) body.manager_sub = managerSub.trim();
      return workforceApi.createWorker(body);
    },
    onSuccess: async (worker) => {
      // Trả Promise để hộp còn ở trạng thái "đang tạo" tới khi danh sách đã tươi
      // (TanStack Query v5 — invalidations-from-mutations).
      // Sơ đồ tổ chức cũng đếm/hiện nhân viên số theo bộ phận ⇒ cũ theo (TD-0594).
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["workers"] }),
        queryClient.invalidateQueries({ queryKey: ["workforce", "org-chart"] }),
      ]);
      onCreated(worker);
    },
  });

  const nameValid = name.trim().length > 0 && name.trim().length <= WORKER_NAME_MAX;
  const canSubmit = nameValid && !create.isPending;

  return (
    <Modal open onClose={onClose} title={t(MSG.title)}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (canSubmit) create.mutate();
        }}
      >
        <Field
          id="worker-create-name"
          label={t(MSG.nameLabel)}
          hint={t(MSG.nameHint, { max: WORKER_NAME_MAX })}
        >
          <TextInput
            id="worker-create-name"
            value={name}
            required
            aria-required="true"
            maxLength={WORKER_NAME_MAX}
            placeholder={t(MSG.namePlaceholder)}
            onChange={(event) => setName(event.target.value)}
          />
        </Field>

        {orgChart.isLoading && <Spinner label={t(MSG.loadingOrg)} />}
        {orgChart.isError && (
          <ErrorNote
            message={workforceErrorMessage(
              orgChart.error,
              t(MSG.orgError),
            )}
          />
        )}

        <Field
          id="worker-create-org-unit"
          label={t(MSG.unitLabel)}
          hint={t(MSG.unitHint)}
        >
          <select
            id="worker-create-org-unit"
            className={SELECT_CLASS}
            value={orgUnitId}
            onChange={(event) => {
              setOrgUnitId(event.target.value);
              // Chức danh lọc theo bộ phận ⇒ đổi bộ phận thì bỏ chức danh cũ,
              // nếu không sẽ gửi một chức danh không thuộc bộ phận vừa chọn.
              setJobRoleId("");
            }}
          >
            <option value="">{t(MSG.noUnit)}</option>
            {units.map((u) => (
              <option key={u.org_unit_id} value={u.org_unit_id}>{u.label}</option>
            ))}
          </select>
        </Field>

        <Field
          id="worker-create-job-role"
          label={t(MSG.roleLabel)}
          hint={
            pickedRole
              ? t(MSG.roleHintPicked, { level: delegationLabel(pickedRole.delegation_level) })
              : t(MSG.roleHint)
          }
        >
          <select
            id="worker-create-job-role"
            className={SELECT_CLASS}
            value={jobRoleId}
            onChange={(event) => setJobRoleId(event.target.value)}
          >
            <option value="">{t(MSG.noRole)}</option>
            {roles.map((r) => (
              <option key={r.job_role_id} value={r.job_role_id}>{r.name}</option>
            ))}
          </select>
        </Field>

        <details className="rounded-xl border border-line-soft bg-card-2 px-4 py-3">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            {t(MSG.advanced)}
          </summary>
          <div className="mt-4 flex flex-col gap-4">
            <Field
              id="worker-create-visibility"
              label={t(MSG.visLabel)}
              hint={t(MSG.visHint, { perm: "workers.publish" })}
            >
              <select
                id="worker-create-visibility"
                className={SELECT_CLASS}
                value={visibility}
                onChange={(event) => setVisibility(event.target.value)}
              >
                {Object.entries(VISIBILITY_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{t(label)}</option>
                ))}
              </select>
            </Field>

            <Field
              id="worker-create-workplace"
              label={t(MSG.wpLabel)}
              hint={t(MSG.wpHint)}
            >
              <select
                id="worker-create-workplace"
                className={SELECT_CLASS}
                value={workplace}
                onChange={(event) => setWorkplace(event.target.value)}
              >
                {Object.entries(WORKPLACE_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{t(label)}</option>
                ))}
              </select>
            </Field>

            <Field
              id="worker-create-manager"
              label={t(MSG.managerLabel)}
              hint={t(MSG.managerHint)}
            >
              <TextInput
                id="worker-create-manager"
                value={managerSub}
                placeholder="finance.head"
                onChange={(event) => setManagerSub(event.target.value)}
              />
            </Field>
          </div>
        </details>

        {create.isError && (
          <ErrorNote message={workforceErrorMessage(create.error, t(MSG.createError))} />
        )}

        <div className="flex items-center justify-end gap-2 border-t border-line pt-4">
          {create.isPending && <Spinner label={t(MSG.creating)} />}
          <Button type="button" variant="ghost" onClick={onClose} disabled={create.isPending}>
            {t(MSG.cancel)}
          </Button>
          <Button type="submit" disabled={!canSubmit}>
            <UserPlus className="h-4 w-4" aria-hidden="true" /> {t(MSG.submit)}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
