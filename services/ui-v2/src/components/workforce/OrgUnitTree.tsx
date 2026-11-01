/**
 * Cây tổ chức: Khối → Phòng → Bộ phận → Chức danh → Nhân viên số.
 *
 * Dựng bằng HTML/CSS có cuộn (section lồng + rail lề trái), KHÔNG phải canvas
 * node-graph: v2 từng vẽ cây này bằng node-graph "fit-all" và ở độ rộng thật nó
 * co xuống ~0.3 nên đọc như canvas trắng (xem màn sơ đồ tổ chức v2 @54d9eed).
 * Mỗi thẻ ở đây luôn ở cỡ chữ đọc được và cuộn.
 */
import { Building2, ChevronDown, ChevronRight, UserRound, Users } from "lucide-react";
import { Badge } from "@/components/ui";
import { Link } from "react-router-dom";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { skillTypeName } from "@/lib/skillTypeLabels";
import {
  delegationLabel, type OrgChartWorker, type OrgUnitNode, orgUnitKindLabel, workerStatusChip,
} from "@/lib/workforceApi";

const MSG = defineMessages({
  jobRole: { id: "work.org-chart.tree.job-role", defaultMessage: "Chức danh", description: "Nhãn nhỏ phía trên tên chức danh trong cây tổ chức" },
  workerCount: { id: "work.org-chart.tree.worker-count", defaultMessage: "{n, plural, other {# nhân viên số}}", description: "Số nhân viên số trong một đơn vị tổ chức" },
  unassigned: { id: "work.org-chart.tree.unassigned", defaultMessage: "Chưa gán chức danh", description: "Nhóm nhân viên số chưa gán chức danh trong một đơn vị" },
});

function WorkerChip({ worker }: { worker: OrgChartWorker }) {
  const status = workerStatusChip(worker.status);
  return (
    <li>
      <Link
        to={`/workforce/${encodeURIComponent(worker.worker_id)}`}
        className="flex items-center gap-2 rounded-lg bg-card-2 px-2.5 py-1.5 transition hover:bg-card focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <UserRound className="h-3.5 w-3.5 shrink-0 text-muted" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-sm text-ink" title={worker.display_name} data-i18n="user-content">{worker.display_name}</span>
        <Badge className={cn("shrink-0 text-[11px]", status.cls)}>{status.text}</Badge>
      </Link>
    </li>
  );
}

/** Tên loại kỹ năng theo `type_id` (từ `/skill-types`); `null` = catalog đang tải ⇒ chưa hiện chip. */
export type SkillNames = ReadonlyMap<string, string> | null;

function JobRoleBlock({ role, open, onToggle, skillNames }: {
  role: OrgUnitNode["job_roles"][number];
  open: boolean;
  onToggle: () => void;
  skillNames: SkillNames;
}) {
  const canExpand = role.workers.length > 0;
  return (
    <div className="rounded-xl border border-line bg-card px-4 py-3 shadow-[var(--shadow-card)]">
      <button
        type="button"
        onClick={() => canExpand && onToggle()}
        aria-expanded={canExpand ? open : undefined}
        className={cn(
          "flex w-full items-start gap-2 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
          canExpand ? "cursor-pointer" : "cursor-default",
        )}
      >
        <Users className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="text-[10px] uppercase tracking-wide text-muted">{t(MSG.jobRole)}</div>
          <div className="text-sm font-medium text-ink" data-i18n="user-content">{role.name}</div>
          <div className="mt-1 text-xs text-muted">{delegationLabel(role.delegation_level)}</div>
          {skillNames && role.default_skill_types.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {role.default_skill_types.map((s) => (
                <Badge key={s} className="bg-line-soft text-[11px] text-muted">{skillTypeName(s, skillNames.get(s))}</Badge>
              ))}
            </div>
          )}
        </div>
        {canExpand && (
          <span className="flex shrink-0 items-center gap-0.5 text-xs text-muted">
            {role.workers.length}
            {open ? <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" /> : <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />}
          </span>
        )}
      </button>
      {open && role.workers.length > 0 && (
        <ul className="mt-3 flex flex-col gap-1.5 border-t border-line-soft pt-3">
          {role.workers.map((w) => <WorkerChip key={w.worker_id} worker={w} />)}
        </ul>
      )}
    </div>
  );
}

export function OrgUnitTree({
  nodes, openIds, onToggle, skillNames = null, depth = 0,
}: {
  nodes: OrgUnitNode[];
  /** Id chức danh/bộ phận đang mở — trang giữ state để toàn cây dùng một nguồn. */
  openIds: Set<string>;
  onToggle: (id: string) => void;
  /** Đổi mã loại kỹ năng của chức danh sang tên hiển thị; xem {@link SkillNames}. */
  skillNames?: SkillNames;
  depth?: number;
}) {
  return (
    <div className="flex flex-col gap-4">
      {nodes.map((node, index) => {
        const key = node.org_unit_id ?? `${node.slug}:${index}`;
        // Nhân viên số đã nằm dưới chức danh của chính họ; phần còn lại là người
        // chưa gán chức danh (hoặc chức danh đã xoá) — hiện riêng, không ẩn.
        const inRoles = new Set(node.job_roles.flatMap((r) => r.workers.map((w) => w.worker_id)));
        const unassigned = node.workers.filter((w) => !inRoles.has(w.worker_id));
        return (
          <section key={key} className="flex flex-col gap-3">
            <div className="flex items-center gap-3 rounded-xl border border-line bg-gradient-ai-soft px-4 py-3">
              <Building2 className="h-5 w-5 shrink-0 text-accent" aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <div className="text-[10px] uppercase tracking-wide text-muted">{orgUnitKindLabel(node.kind)}</div>
                <h3 className={cn("break-words font-semibold text-ink", depth === 0 ? "text-lg" : "text-base")} title={node.name} data-i18n="user-content">{node.name}</h3>
              </div>
              <div className="shrink-0 text-xs text-muted">{t(MSG.workerCount, { n: node.worker_count })}</div>
            </div>

            {(node.job_roles.length > 0 || unassigned.length > 0 || node.children.length > 0) && (
              <div className="ml-2 flex flex-col gap-3 border-l-2 border-line-soft pl-4">
                {node.job_roles.length > 0 && (
                  <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,260px),1fr))] gap-3">
                    {node.job_roles.map((role) => (
                      <JobRoleBlock
                        key={role.job_role_id}
                        role={role}
                        open={openIds.has(role.job_role_id)}
                        onToggle={() => onToggle(role.job_role_id)}
                        skillNames={skillNames}
                      />
                    ))}
                  </div>
                )}

                {unassigned.length > 0 && (
                  <div className="rounded-xl border border-dashed border-line bg-card px-4 py-3">
                    <div className="text-xs font-medium text-muted">{t(MSG.unassigned)}</div>
                    <ul className="mt-2 flex flex-col gap-1.5">
                      {unassigned.map((w) => <WorkerChip key={w.worker_id} worker={w} />)}
                    </ul>
                  </div>
                )}

                {node.children.length > 0 && (
                  <OrgUnitTree nodes={node.children} openIds={openIds} onToggle={onToggle} skillNames={skillNames} depth={depth + 1} />
                )}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
