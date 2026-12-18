/**
 * Hồ sơ một nhân viên số (`/workforce/:workerId`).
 *
 * Ba nguồn, mỗi nguồn một việc:
 *   • `GET /workers/{id}`          → thông tin + quy trình phụ trách + số đo
 *   • `GET /workforce/org-chart`   → `default_skill_types` của CHỨC DANH (nguồn
 *     chuẩn của "kỹ năng" — `Worker` không có field này, ADR-0058 §6 / OQ-22)
 *   • `GET /skill-types`           → nhãn + mô tả cho từng mã kỹ năng
 *
 * Hai query sau chỉ chạy khi nhân viên số có chức danh (`enabled`), để không gọi
 * thừa khi chắc chắn không dùng được kết quả.
 */
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { Badge, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { findJobRoleSkillTypes } from "@/components/workforce/orgChartModel";
import { WorkerFacts, WorkerSkills, WorkerWorkflows } from "@/components/workforce/WorkerPanels";
import { WorkerLifecycle } from "@/components/workforce/WorkerLifecycle";
import { WorkerMembers } from "@/components/workforce/WorkerMembers";
import { WorkerConnectionsPanel } from "@/components/connections/ConnectionReadiness";
import { defineMessages, t } from "@/lib/i18n";
import { workerStatusChip, workforceApi, workforceErrorMessage } from "@/lib/workforceApi";

const MSG = defineMessages({
  loading: { id: "work.worker.page.loading", defaultMessage: "Đang tải hồ sơ nhân viên số…", description: "Spinner khi tải hồ sơ" },
  loadError: { id: "work.worker.page.load-error", defaultMessage: "Không tải được hồ sơ nhân viên số.", description: "Lỗi tải hồ sơ" },
  jobRole: { id: "work.worker.page.job-role", defaultMessage: "Chức danh: {name}", description: "Mô tả dưới tiêu đề hồ sơ; {name} = tên chức danh" },
  noJobRole: { id: "work.worker.page.no-job-role", defaultMessage: "Chưa gán chức danh", description: "Khi nhân viên số chưa có chức danh" },
  orgError: { id: "work.worker.page.org-error", defaultMessage: "Không tra được kỹ năng theo chức danh (không tải được sơ đồ tổ chức).", description: "Lỗi tải sơ đồ tổ chức trên hồ sơ" },
  back: { id: "work.worker.page.back", defaultMessage: "Danh sách nhân viên số", description: "Liên kết quay về danh sách nhân viên số" },
});

export function WorkforceWorkerPage() {
  const { workerId = "" } = useParams();

  const worker = useQuery({
    queryKey: ["workers", "detail", workerId],
    queryFn: () => workforceApi.getWorker(workerId),
    enabled: !!workerId,
  });

  const jobRoleId = worker.data?.job_role?.id ?? null;
  const orgChart = useQuery({
    queryKey: ["workforce", "org-chart"],
    queryFn: () => workforceApi.getOrgChart(),
    enabled: !!jobRoleId,
    staleTime: 5 * 60 * 1000,
  });
  const catalog = useQuery({
    queryKey: ["skill-types"],
    queryFn: () => workforceApi.listSkillTypes(),
    enabled: !!jobRoleId,
    staleTime: 5 * 60 * 1000,
  });

  if (worker.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (worker.isError) {
    return (
      <div className="ao-rise">
        <BackLink />
        <ErrorNote message={workforceErrorMessage(worker.error, t(MSG.loadError))} />
      </div>
    );
  }
  if (!worker.data) return null;

  const data = worker.data;
  const status = workerStatusChip(data.status);
  const skillTypeIds = jobRoleId
    ? findJobRoleSkillTypes(orgChart.data ?? [], jobRoleId)
    : null;

  return (
    <div className="ao-rise">
      <BackLink />
      <PageHeader
        title={data.display_name}
        titleIsUserContent
        descInline
        desc={data.job_role?.name ? t(MSG.jobRole, { name: data.job_role.name }) : t(MSG.noJobRole)}
        actions={<Badge className={status.cls}>{status.text}</Badge>}
      />

      {/* Org chart chỉ phục vụ mảng "Kỹ năng" — lỗi ở đây KHÔNG được che hồ sơ. */}
      {jobRoleId && orgChart.isError && (
        <div className="mb-5">
          <ErrorNote message={workforceErrorMessage(orgChart.error, t(MSG.orgError))} />
        </div>
      )}

      <div className="flex flex-col gap-5">
        <WorkerFacts worker={data} />
        <div className="grid gap-5 lg:grid-cols-2">
          <WorkerWorkflows worker={data} />
          <WorkerSkills
            worker={data}
            skillTypeIds={skillTypeIds}
            catalog={catalog.data ?? []}
            loading={!!jobRoleId && (orgChart.isLoading || catalog.isLoading)}
          />
        </div>
        {/* v3-teach-byot O-3: ai được giao nhân viên số này (quyền chạy + người duyệt là dữ liệu). */}
        <WorkerMembers workerId={workerId} />
        {/* mcp-enabler T-7: kết nối hệ thống của mọi quy trình + gắn theo hệ thống (chủ sở hữu). */}
        <WorkerConnectionsPanel workerId={workerId} />
        {/* R-3: chuyển người sở hữu / lưu trữ — ghi qua `/workers/{id}/…`. */}
        <WorkerLifecycle worker={data} />
      </div>
    </div>
  );
}

function BackLink() {
  return (
    <Link
      to="/workforce"
      className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <ArrowLeft className="h-4 w-4" aria-hidden="true" /> {t(MSG.back)}
    </Link>
  );
}
