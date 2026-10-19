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
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { Modal } from "@/components/sessions/Modal";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { flattenOrgUnitOptions, jobRoleOptions } from "@/components/workforce/orgChartModel";
import {
  delegationLabel, VISIBILITY_LABELS, WORKER_NAME_MAX, type Worker, type WorkerCreateBody,
  workforceApi, workforceErrorMessage, WORKPLACE_LABELS,
} from "@/lib/workforceApi";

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

  /**
   * `Modal` khai `useEffect(..., [open, onClose])` và effect đó focus lại phần tử
   * đầu tiên trong hộp. Nếu `onClose` đổi định danh giữa các lần render (trang cha
   * render lại khi query tươi), effect chạy lại và GIÀNH focus khỏi ô đang nhập.
   * Giữ một `onClose` ổn định ở đây để hộp không phụ thuộc vào việc người gọi có
   * `useCallback` hay không (sửa tận gốc ở Modal: sổ nợ TD-0581).
   */
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  const dismiss = useCallback(() => onCloseRef.current(), []);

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
      await queryClient.invalidateQueries({ queryKey: ["workers"] });
      onCreated(worker);
    },
  });

  const nameValid = name.trim().length > 0 && name.trim().length <= WORKER_NAME_MAX;
  const canSubmit = nameValid && !create.isPending;

  return (
    <Modal open onClose={dismiss} title="Tạo nhân viên số">
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (canSubmit) create.mutate();
        }}
      >
        <Field
          id="worker-create-name"
          label="Tên nhân viên số"
          hint={`Tên để mọi người gọi, ví dụ: An Kế. Tối đa ${WORKER_NAME_MAX} ký tự.`}
        >
          <TextInput
            id="worker-create-name"
            value={name}
            required
            aria-required="true"
            maxLength={WORKER_NAME_MAX}
            placeholder="An Kế"
            onChange={(event) => setName(event.target.value)}
          />
        </Field>

        {orgChart.isLoading && <Spinner label="Đang tải sơ đồ tổ chức…" />}
        {orgChart.isError && (
          <ErrorNote
            message={workforceErrorMessage(
              orgChart.error,
              "Không tải được sơ đồ tổ chức — vẫn tạo được nhưng chưa gán bộ phận/chức danh.",
            )}
          />
        )}

        <Field
          id="worker-create-org-unit"
          label="Bộ phận"
          hint="Để trống nếu chưa biết — gán sau cũng được."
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
            <option value="">Chưa gán bộ phận</option>
            {units.map((u) => (
              <option key={u.org_unit_id} value={u.org_unit_id}>{u.label}</option>
            ))}
          </select>
        </Field>

        <Field
          id="worker-create-job-role"
          label="Chức danh"
          hint={
            pickedRole
              ? `Kỹ năng và mức uỷ quyền theo chức danh này: ${delegationLabel(pickedRole.delegation_level)}.`
              : "Chức danh quyết định kỹ năng và mức uỷ quyền. Để trống thì gán sau."
          }
        >
          <select
            id="worker-create-job-role"
            className={SELECT_CLASS}
            value={jobRoleId}
            onChange={(event) => setJobRoleId(event.target.value)}
          >
            <option value="">Chưa gán chức danh</option>
            {roles.map((r) => (
              <option key={r.job_role_id} value={r.job_role_id}>{r.name}</option>
            ))}
          </select>
        </Field>

        <details className="rounded-xl border border-line-soft bg-card-2 px-4 py-3">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            Thiết lập nâng cao
          </summary>
          <div className="mt-4 flex flex-col gap-4">
            <Field
              id="worker-create-visibility"
              label="Phạm vi chia sẻ"
              hint="Mặc định chỉ bạn thấy. Chia sẻ rộng hơn cần quyền công bố (workers.publish)."
            >
              <select
                id="worker-create-visibility"
                className={SELECT_CLASS}
                value={visibility}
                onChange={(event) => setVisibility(event.target.value)}
              >
                {Object.entries(VISIBILITY_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>

            <Field
              id="worker-create-workplace"
              label="Nơi làm việc"
              hint="Chạy trên máy chủ nền tảng, hay trên máy của người dùng."
            >
              <select
                id="worker-create-workplace"
                className={SELECT_CLASS}
                value={workplace}
                onChange={(event) => setWorkplace(event.target.value)}
              >
                {Object.entries(WORKPLACE_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>

            <Field
              id="worker-create-manager"
              label="Người quản lý"
              hint="Tên đăng nhập trong hệ thống, ví dụ: finance.head. Người quản lý cũng sửa được nhân viên số này."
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
          <ErrorNote message={workforceErrorMessage(create.error, "Không tạo được nhân viên số.")} />
        )}

        <div className="flex items-center justify-end gap-2 border-t border-line pt-4">
          {create.isPending && <Spinner label="Đang tạo…" />}
          <Button type="button" variant="ghost" onClick={dismiss} disabled={create.isPending}>
            Huỷ
          </Button>
          <Button type="submit" disabled={!canSubmit}>
            <UserPlus className="h-4 w-4" aria-hidden="true" /> Tạo
          </Button>
        </div>
      </form>
    </Modal>
  );
}
