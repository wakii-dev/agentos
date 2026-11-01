/**
 * Các mảng của hồ sơ một nhân viên số: thông tin hành chính, quy trình phụ trách,
 * và kỹ năng theo chức danh.
 *
 * **Kỹ năng là dữ liệu DẪN XUẤT, không phải field của `Worker`.** Mô hình v3
 * (ADR-0058 §6 / OQ-22, xem docstring `services/api/routes_workers.py`): loại kỹ
 * năng một nhân viên số phụ trách đến từ CHỨC DANH của nó —
 * `job_roles.default_skill_types`. Trang truyền sẵn `skillTypeIds` lấy từ
 * `/workforce/org-chart` + nhãn từ `/skill-types`; component này chỉ hiển thị, và
 * khi thiếu dữ liệu thì NÓI RÕ thiếu ở đâu thay vì đoán.
 */
import { type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, Layers3, Sparkles } from "lucide-react";
import { Badge, Card } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { skillTypeCategoryLabel, skillTypeName } from "@/lib/skillTypeLabels";
import { navLabel, TEACH_PATH } from "@/lib/nav";
import {
  delegationLabel, okRateLabel, type SkillType, type Worker, visibilityLabel, workplaceLabel,
} from "@/lib/workforceApi";

const MSG = defineMessages({
  infoTitle: { id: "work.worker.facts.title", defaultMessage: "Thông tin", description: "Tiêu đề thẻ thông tin hồ sơ nhân viên số" },
  jobRole: { id: "work.worker.facts.job-role", defaultMessage: "Chức danh", description: "Nhãn trường chức danh" },
  unassigned: { id: "work.worker.facts.unassigned", defaultMessage: "Chưa gán", description: "Chức danh chưa được gán" },
  unit: { id: "work.worker.facts.unit", defaultMessage: "Bộ phận", description: "Nhãn trường bộ phận" },
  noUnit: { id: "work.worker.facts.no-unit", defaultMessage: "Chưa thuộc bộ phận", description: "Nhân viên số chưa thuộc bộ phận nào" },
  delegation: { id: "work.worker.facts.delegation", defaultMessage: "Mức uỷ quyền", description: "Nhãn trường cấp uỷ quyền L0–L5" },
  visibility: { id: "work.worker.facts.visibility", defaultMessage: "Phạm vi chia sẻ", description: "Nhãn trường phạm vi chia sẻ" },
  workplace: { id: "work.worker.facts.workplace", defaultMessage: "Nơi làm việc", description: "Nhãn trường nơi làm việc" },
  owner: { id: "work.worker.facts.owner", defaultMessage: "Người sở hữu", description: "Nhãn trường người sở hữu" },
  manager: { id: "work.worker.facts.manager", defaultMessage: "Người quản lý", description: "Nhãn trường người quản lý" },
  createdAt: { id: "work.worker.facts.created-at", defaultMessage: "Ngày tạo", description: "Nhãn trường ngày tạo" },
  updatedAt: { id: "work.worker.facts.updated-at", defaultMessage: "Cập nhật", description: "Nhãn trường lần cập nhật cuối" },
  usage30d: { id: "work.worker.facts.usage-30d", defaultMessage: "30 ngày gần nhất: <b>{n}</b> ca", description: "Số ca làm 30 ngày gần nhất; {n} in đậm qua thẻ <b>" },
  lastRun: { id: "work.worker.facts.last-run", defaultMessage: "Ca gần nhất: {at}", description: "Thời điểm ca làm gần nhất; {at} = ngày giờ đã định dạng" },
  openIssues: { id: "work.worker.facts.open-issues", defaultMessage: "{n, plural, other {# việc cần xử lý}}", description: "Số việc (báo sai) đang mở cần xử lý" },
  workflowsTitle: { id: "work.worker.workflows.title", defaultMessage: "Quy trình phụ trách", description: "Tiêu đề thẻ các quy trình nhân viên số phụ trách" },
  noWorkflows: { id: "work.worker.workflows.empty", defaultMessage: "Nhân viên số này chưa phụ trách quy trình nào. Sang tab “{tab}” để giao việc.", description: "Khi nhân viên số chưa phụ trách quy trình; {tab} = tên tab Dạy việc" },
  version: { id: "work.worker.workflows.version", defaultMessage: "bản {v}", description: "Huy hiệu số phiên bản quy trình; {v} = số phiên bản" },
  skillsTitle: { id: "work.worker.skills.title", defaultMessage: "Kỹ năng", description: "Tiêu đề thẻ kỹ năng theo chức danh" },
  skillsByRoleNamed: { id: "work.worker.skills.by-role-named", defaultMessage: "Theo chức danh “{role}” — đổi kỹ năng thì sửa ở chức danh, không sửa trên từng nhân viên số.", description: "Giải thích kỹ năng đến từ chức danh; {role} = tên chức danh" },
  skillsByRole: { id: "work.worker.skills.by-role", defaultMessage: "Theo chức danh được gán — đổi kỹ năng thì sửa ở chức danh, không sửa trên từng nhân viên số.", description: "Giải thích kỹ năng đến từ chức danh (khi chưa có tên chức danh)" },
  loading: { id: "work.worker.skills.loading", defaultMessage: "Đang tra danh mục kỹ năng…", description: "Đang tải danh mục loại kỹ năng" },
  noRole: { id: "work.worker.skills.no-role", defaultMessage: "Chưa gán chức danh nên chưa xác định được kỹ năng.", description: "Khi chưa gán chức danh" },
  roleMissing: { id: "work.worker.skills.role-missing", defaultMessage: "Không tra được chức danh “{role}” trong sơ đồ tổ chức — có thể chức danh đã bị xoá.", description: "Chức danh không có trong sơ đồ tổ chức; {role} = tên chức danh" },
  noDefaults: { id: "work.worker.skills.no-defaults", defaultMessage: "Chức danh này chưa khai loại kỹ năng mặc định.", description: "Chức danh chưa có loại kỹ năng mặc định" },
  unknownType: { id: "work.worker.skills.unknown-type", defaultMessage: "Mã <code>{id}</code> chưa có trong danh mục loại kỹ năng.", description: "Mã loại kỹ năng không có trong danh mục; {id} = mã, bọc thẻ <code>" },
});

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium uppercase tracking-wide text-muted">{label}</dt>
      <dd className="mt-1 truncate text-sm text-ink">{children}</dd>
    </div>
  );
}

export function WorkerFacts({ worker }: { worker: Worker }) {
  const unitPath = worker.org_unit?.path ?? [];
  return (
    <Card>
      <h2 className="text-base font-semibold text-ink">{t(MSG.infoTitle)}</h2>
      <dl className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        <Fact label={t(MSG.jobRole)}>{worker.job_role?.name ?? t(MSG.unassigned)}</Fact>
        <Fact label={t(MSG.unit)}>
          {worker.org_unit ? (unitPath.length > 1 ? unitPath.join(" › ") : worker.org_unit.name) : t(MSG.noUnit)}
        </Fact>
        <Fact label={t(MSG.delegation)}>{delegationLabel(worker.delegation_level)}</Fact>
        <Fact label={t(MSG.visibility)}>{visibilityLabel(worker.visibility)}</Fact>
        <Fact label={t(MSG.workplace)}>{workplaceLabel(worker.workplace)}</Fact>
        <Fact label={t(MSG.owner)}>{worker.owner_sub ?? "—"}</Fact>
        <Fact label={t(MSG.manager)}>{worker.manager_sub ?? "—"}</Fact>
        <Fact label={t(MSG.createdAt)}>{fmtDateTime(worker.created_at)}</Fact>
        <Fact label={t(MSG.updatedAt)}>{fmtDateTime(worker.updated_at)}</Fact>
      </dl>
      <div className="mt-5 flex flex-wrap items-center gap-4 border-t border-line-soft pt-4 text-sm text-muted">
        <span>{tNode(MSG.usage30d, { n: worker.usage?.runs_30d ?? 0, b: (chunks) => <strong className="font-semibold text-ink">{chunks}</strong> })}</span>
        <span>{okRateLabel(worker.usage?.ok_rate)}</span>
        {worker.usage?.last_run_at && <span>{t(MSG.lastRun, { at: fmtDateTime(worker.usage.last_run_at) })}</span>}
        {worker.open_issues > 0 && (
          <span className="flex items-center gap-1.5 text-status-warn">
            <AlertCircle className="h-4 w-4" aria-hidden="true" />
            {t(MSG.openIssues, { n: worker.open_issues })}
          </span>
        )}
      </div>
    </Card>
  );
}

export function WorkerWorkflows({ worker }: { worker: Worker }) {
  return (
    <Card>
      <h2 className="text-base font-semibold text-ink">{t(MSG.workflowsTitle)}</h2>
      {worker.workflows.length === 0 ? (
        <p className="mt-3 text-sm leading-6 text-muted">
          {t(MSG.noWorkflows, { tab: navLabel(TEACH_PATH) })}
        </p>
      ) : (
        <ul className="mt-4 flex flex-col gap-2">
          {worker.workflows.map((w) => (
            <li key={w.id}>
              <Link
                to={`/workflows/${encodeURIComponent(w.id)}`}
                className="flex items-center gap-3 rounded-xl border border-line-soft bg-card-2 px-4 py-3 transition hover:border-accent/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <Layers3 className="h-4 w-4 shrink-0 text-tab-workflows" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate text-sm font-medium text-ink" data-i18n="user-content">{w.name}</span>
                {w.version != null && <Badge className="bg-line-soft text-muted">{t(MSG.version, { v: w.version })}</Badge>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function WorkerSkills({
  worker, skillTypeIds, catalog, loading,
}: {
  worker: Worker;
  /** `default_skill_types` của chức danh — `null` khi chưa tra được chức danh. */
  skillTypeIds: string[] | null;
  /** `/skill-types` để đổi mã sang nhãn; rỗng khi chưa tải xong. */
  catalog: SkillType[];
  loading: boolean;
}) {
  const byId = new Map(catalog.map((st) => [st.type_id, st]));
  return (
    <Card>
      <h2 className="text-base font-semibold text-ink">{t(MSG.skillsTitle)}</h2>
      <p className="mt-1 text-xs leading-5 text-muted">
        {worker.job_role?.name ? t(MSG.skillsByRoleNamed, { role: worker.job_role.name }) : t(MSG.skillsByRole)}
      </p>

      {loading && <p className="mt-3 text-sm text-muted">{t(MSG.loading)}</p>}

      {!loading && !worker.job_role && (
        <p className="mt-3 text-sm leading-6 text-muted">
          {t(MSG.noRole)}
        </p>
      )}

      {!loading && worker.job_role && skillTypeIds === null && (
        <p className="mt-3 text-sm leading-6 text-muted">
          {t(MSG.roleMissing, { role: worker.job_role.name })}
        </p>
      )}

      {!loading && skillTypeIds !== null && skillTypeIds.length === 0 && (
        <p className="mt-3 text-sm leading-6 text-muted">
          {t(MSG.noDefaults)}
        </p>
      )}

      {!loading && skillTypeIds !== null && skillTypeIds.length > 0 && (
        <ul className="mt-4 flex flex-col gap-2">
          {skillTypeIds.map((id) => {
            const st = byId.get(id);
            return (
              <li
                key={id}
                className="flex items-start gap-3 rounded-xl border border-line-soft bg-card-2 px-4 py-3"
              >
                <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-ink">{st ? skillTypeName(id, st.display_name) : id}</span>
                    {st && skillTypeCategoryLabel(st) && <Badge className="bg-line-soft text-muted">{skillTypeCategoryLabel(st)}</Badge>}
                  </div>
                  {st?.description && <p className="mt-1 text-xs leading-5 text-muted">{st.description}</p>}
                  {!st && (
                    <p className="mt-1 text-xs leading-5 text-status-warn">
                      {tNode(MSG.unknownType, { id, code: (chunks) => <code>{chunks}</code> })}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
