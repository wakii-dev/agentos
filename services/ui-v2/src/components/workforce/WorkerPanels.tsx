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
import { navLabel, TEACH_PATH } from "@/lib/nav";
import {
  delegationLabel, okRateLabel, type SkillType, type Worker, visibilityLabel, workplaceLabel,
} from "@/lib/workforceApi";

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
      <h2 className="text-base font-semibold text-ink">Thông tin</h2>
      <dl className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        <Fact label="Chức danh">{worker.job_role?.name ?? "Chưa gán"}</Fact>
        <Fact label="Bộ phận">
          {worker.org_unit ? (unitPath.length > 1 ? unitPath.join(" › ") : worker.org_unit.name) : "Chưa thuộc bộ phận"}
        </Fact>
        <Fact label="Mức uỷ quyền">{delegationLabel(worker.delegation_level)}</Fact>
        <Fact label="Phạm vi chia sẻ">{visibilityLabel(worker.visibility)}</Fact>
        <Fact label="Nơi làm việc">{workplaceLabel(worker.workplace)}</Fact>
        <Fact label="Người sở hữu">{worker.owner_sub ?? "—"}</Fact>
        <Fact label="Người quản lý">{worker.manager_sub ?? "—"}</Fact>
        <Fact label="Ngày tạo">{fmtDateTime(worker.created_at)}</Fact>
        <Fact label="Cập nhật">{fmtDateTime(worker.updated_at)}</Fact>
      </dl>
      <div className="mt-5 flex flex-wrap items-center gap-4 border-t border-line-soft pt-4 text-sm text-muted">
        <span>30 ngày gần nhất: <strong className="font-semibold text-ink">{worker.usage?.runs_30d ?? 0}</strong> ca</span>
        <span>{okRateLabel(worker.usage?.ok_rate)}</span>
        {worker.usage?.last_run_at && <span>Ca gần nhất: {fmtDateTime(worker.usage.last_run_at)}</span>}
        {worker.open_issues > 0 && (
          <span className="flex items-center gap-1.5 text-status-warn">
            <AlertCircle className="h-4 w-4" aria-hidden="true" />
            {worker.open_issues} việc cần xử lý
          </span>
        )}
      </div>
    </Card>
  );
}

export function WorkerWorkflows({ worker }: { worker: Worker }) {
  return (
    <Card>
      <h2 className="text-base font-semibold text-ink">Quy trình phụ trách</h2>
      {worker.workflows.length === 0 ? (
        <p className="mt-3 text-sm leading-6 text-muted">
          Nhân viên số này chưa phụ trách quy trình nào. Sang tab “{navLabel(TEACH_PATH)}” để giao việc.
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
                <span className="min-w-0 flex-1 truncate text-sm font-medium text-ink">{w.name}</span>
                {w.version != null && <Badge className="bg-line-soft text-muted">bản {w.version}</Badge>}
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
  const byId = new Map(catalog.map((t) => [t.type_id, t]));
  return (
    <Card>
      <h2 className="text-base font-semibold text-ink">Kỹ năng</h2>
      <p className="mt-1 text-xs leading-5 text-muted">
        Theo chức danh {worker.job_role?.name ? `“${worker.job_role.name}”` : "được gán"} — đổi kỹ năng thì sửa ở chức danh, không sửa trên từng nhân viên số.
      </p>

      {loading && <p className="mt-3 text-sm text-muted">Đang tra danh mục kỹ năng…</p>}

      {!loading && !worker.job_role && (
        <p className="mt-3 text-sm leading-6 text-muted">
          Chưa gán chức danh nên chưa xác định được kỹ năng.
        </p>
      )}

      {!loading && worker.job_role && skillTypeIds === null && (
        <p className="mt-3 text-sm leading-6 text-muted">
          Không tra được chức danh “{worker.job_role.name}” trong sơ đồ tổ chức — có thể chức danh đã bị xoá.
        </p>
      )}

      {!loading && skillTypeIds !== null && skillTypeIds.length === 0 && (
        <p className="mt-3 text-sm leading-6 text-muted">
          Chức danh này chưa khai loại kỹ năng mặc định.
        </p>
      )}

      {!loading && skillTypeIds !== null && skillTypeIds.length > 0 && (
        <ul className="mt-4 flex flex-col gap-2">
          {skillTypeIds.map((id) => {
            const t = byId.get(id);
            return (
              <li
                key={id}
                className="flex items-start gap-3 rounded-xl border border-line-soft bg-card-2 px-4 py-3"
              >
                <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-ink">{t?.display_name ?? id}</span>
                    {t?.category_label && <Badge className="bg-line-soft text-muted">{t.category_label}</Badge>}
                  </div>
                  {t?.description && <p className="mt-1 text-xs leading-5 text-muted">{t.description}</p>}
                  {!t && (
                    <p className="mt-1 text-xs leading-5 text-status-warn">
                      Mã <code>{id}</code> chưa có trong danh mục loại kỹ năng.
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
