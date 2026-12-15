import { Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { lazy, Suspense, type ReactNode } from "react";
import { api } from "@/lib/api";
import { WORK_INTAKE_MANAGE_PATH, WORK_INTAKE_MINE_PATH, WORK_INTAKE_PATH } from "@/lib/nav";
import { AppShell } from "@/components/AppShell";
import { Spinner } from "@/components/ui";
import { LoginPage } from "@/pages/Login";
import { OverviewPage } from "@/pages/Overview";
import { WorkflowsPage } from "@/pages/Workflows";
import { WorkflowDetailPage } from "@/pages/WorkflowDetail";
import { RunResultPage } from "@/pages/RunResult";
import { RunsPage } from "@/pages/Runs";
import { SessionsPage } from "@/pages/Sessions";
import { MyConnectionsPage } from "@/pages/MyConnections";
import { DepartmentStaffPage } from "@/pages/DepartmentStaff";
import { TeamCreatePage } from "@/pages/TeamCreate";
import { TeachWorkflowPage } from "@/pages/TeachWorkflow";
import { ActivatedWorkflowDetailPage } from "@/pages/ActivatedWorkflowDetail";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { KbChatPage } from "@/pages/KbChat";
import { KbAdminPage } from "@/pages/KbAdmin";
import { GuardAdminPage } from "@/pages/GuardAdmin";
import { WorkforcePage } from "@/pages/Workforce";
import { WorkforceWorkerPage } from "@/pages/WorkforceWorker";
import { WorkforceOrgChartPage } from "@/pages/WorkforceOrgChart";
import { DevicesPage } from "@/pages/Devices";
import { SkillTypeProposalsPage } from "@/pages/SkillTypeProposals";
import { ApprovalsPage } from "@/pages/Approvals";
import { TasksPage } from "@/pages/Tasks";
import { AuditPage } from "@/pages/Audit";
import { TemplatesPage } from "@/pages/Templates";
import { TemplatesRunPage } from "@/pages/TemplatesRun";
import { InsightsPage, isInsightsTab } from "@/pages/Insights";
import { NotFoundPage } from "@/pages/NotFound";
import { RecordingStudioPage } from "@/pages/RecordingStudio";
import { RecordingStudioReviewPage } from "@/pages/RecordingStudioReview";
import { RecordingStudioEditPage } from "@/pages/RecordingStudioEdit";
import { SettingsPage } from "@/pages/Settings";
import { MyFeedbackPage } from "@/pages/MyFeedback";
import { AdminUsersPage } from "@/pages/admin/AdminUsers";
import { AdminRbacPage } from "@/pages/admin/AdminRbac";
import { AdminPoliciesPage } from "@/pages/admin/AdminPolicies";
import { AdminAutoApprovalPage } from "@/pages/admin/AdminAutoApproval";
import { AdminAutoApprovalLogPage } from "@/pages/admin/AdminAutoApprovalLog";
import { AdminDepartmentsPage } from "@/pages/admin/AdminDepartments";
import { AdminTenantsPage } from "@/pages/admin/AdminTenants";
import { AdminDomainsPage } from "@/pages/admin/AdminDomains";
import { AdminSettingsPage } from "@/pages/admin/AdminSettings";
import { AdminMcpServersPage } from "@/pages/admin/AdminMcpServers";
import { AdminCapabilitiesPage } from "@/pages/admin/AdminCapabilities";
import { AdminReferenceTablesPage } from "@/pages/admin/AdminReferenceTables";

/**
 * "Đăng ký Oshin số" (spec work-intake T-22): các trang nạp LƯỜI — stylesheet scoped + font tự host của luồng
 * kể việc, sơ đồ luồng và màn Quản lý không vào chunk chính của Portal.
 */
const WorkIntakePage = lazy(() => import("@/pages/WorkIntake").then((m) => ({ default: m.WorkIntakePage })));
const WorkIntakeMinePage = lazy(() => import("@/pages/WorkIntakeMine").then((m) => ({ default: m.WorkIntakeMinePage })));
const WorkIntakeDetailPage = lazy(() => import("@/pages/WorkIntakeDetail").then((m) => ({ default: m.WorkIntakeDetailPage })));
const WorkIntakeManagePage = lazy(() => import("@/pages/WorkIntakeManage").then((m) => ({ default: m.WorkIntakeManagePage })));
const WorkIntakeManageDetailPage = lazy(() => import("@/pages/WorkIntakeManage").then((m) => ({ default: m.WorkIntakeManageDetailPage })));

/** Trang nạp lười trong khung đã đăng nhập: Spinner trong lúc tải chunk. */
function LazyPage({ children }: { children: ReactNode }) {
  return <RequireAuth><Suspense fallback={<Spinner />}>{children}</Suspense></RequireAuth>;
}

/** Chặn truy cập khi chưa đăng nhập (auth default-DENY — spec R-8). */
/** O-7: link cũ `/teams/...` → đường mới, giữ nguyên mã trong URL. */
function LegacyRedirect({ to, param }: { to: (id: string) => string; param: string }) {
  const params = useParams();
  return <Navigate to={to(encodeURIComponent(params[param] ?? ""))} replace />;
}

/** `/insights/:tab` với tab không có ⇒ "Không tìm thấy" thay vì âm thầm rơi về tab Giá trị (#1736). */
function InsightsTabRoute() {
  const { tab } = useParams<{ tab: string }>();
  return isInsightsTab(tab) ? <InsightsPage /> : <NotFoundPage />;
}

function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation();
  if (!api.isAuthed()) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return <AppShell>{children}</AppShell>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<Navigate to="/overview" replace />} />
      <Route path="/overview" element={<RequireAuth><OverviewPage /></RequireAuth>} />
      <Route path="/workflows" element={<RequireAuth><WorkflowsPage /></RequireAuth>} />
      <Route path="/workflows/:id" element={<RequireAuth><WorkflowDetailPage /></RequireAuth>} />
      <Route path="/workflows/:id/run" element={<RequireAuth><WorkflowRunPage /></RequireAuth>} />
      <Route path="/runs" element={<RequireAuth><RunsPage /></RequireAuth>} />
      <Route path="/runs/:id" element={<RequireAuth><RunResultPage /></RequireAuth>} />
      {/* Hỏi đáp quy định (T-7). Hội thoại mở theo URL → refresh/Back giữ lịch sử (R-09). */}
      <Route path="/kb-chat" element={<RequireAuth><KbChatPage /></RequireAuth>} />
      <Route path="/kb-chat/:conversationId" element={<RequireAuth><KbChatPage /></RequireAuth>} />
      <Route path="/kb-admin" element={<RequireAuth><KbAdminPage /></RequireAuth>} />
      <Route path="/content-safety" element={<RequireAuth><GuardAdminPage /></RequireAuth>} />
      <Route path="/sessions" element={<RequireAuth><SessionsPage /></RequireAuth>} />
      {/* Kết nối của tôi (mcp-enabler T-7): mã truy cập cá nhân cho hệ thống skill_owner_secret. */}
      <Route path="/my-connections" element={<RequireAuth><MyConnectionsPage /></RequireAuth>} />
      {/* Đăng ký Oshin số (spec work-intake §FE IA): luồng kể việc (Tổng quan + 3 bước), Việc của tôi, chi tiết,
          Quản lý. Segment tĩnh "new"/"mine"/"manage" thắng ":id". Cổng quyền: mục nav + ROUTE_GATES (AD-28). */}
      <Route path={WORK_INTAKE_PATH} element={<LazyPage><WorkIntakePage view="home" /></LazyPage>} />
      <Route path={`${WORK_INTAKE_PATH}/new`} element={<LazyPage><WorkIntakePage view="story" /></LazyPage>} />
      <Route path={WORK_INTAKE_MINE_PATH} element={<LazyPage><WorkIntakeMinePage /></LazyPage>} />
      <Route path={WORK_INTAKE_MANAGE_PATH} element={<LazyPage><WorkIntakeManagePage /></LazyPage>} />
      <Route path={`${WORK_INTAKE_MANAGE_PATH}/:id`} element={<LazyPage><WorkIntakeManageDetailPage /></LazyPage>} />
      <Route path={`${WORK_INTAKE_PATH}/:id`} element={<LazyPage><WorkIntakeDetailPage /></LazyPage>} />
      <Route path={`${WORK_INTAKE_PATH}/:id/story`} element={<LazyPage><WorkIntakePage view="story" /></LazyPage>} />
      <Route path={`${WORK_INTAKE_PATH}/:id/questions`} element={<LazyPage><WorkIntakePage view="questions" /></LazyPage>} />
      <Route path={`${WORK_INTAKE_PATH}/:id/six-clear`} element={<LazyPage><WorkIntakePage view="six-clear" /></LazyPage>} />
      {/* Dạy việc (v3-teach-byot O-1/O-2): hội thoại là bề mặt chính, wizard là biểu mẫu
          dự phòng trên CÙNG phiên. Segment tĩnh "new"/"drafts" thắng "/workflows/:id". */}
      <Route path="/workflows/new" element={<RequireAuth><TeachWorkflowPage /></RequireAuth>} />
      <Route path="/workflows/new/:sessionId" element={<RequireAuth><TeachWorkflowPage /></RequireAuth>} />
      <Route path="/workflows/drafts" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
      <Route path="/workflows/:workflowId/detail" element={<RequireAuth><ActivatedWorkflowDetailPage /></RequireAuth>} />
      {/* O-7: /teams/* không còn là bề mặt người dùng — chuyển hướng để link cũ không chết. */}
      <Route path="/teams" element={<Navigate to="/workflows/new" replace />} />
      <Route path="/teams/new" element={<Navigate to="/workflows/new" replace />} />
      <Route path="/teams/workflows/:workflowId" element={<LegacyRedirect to={(id) => `/workflows/${id}/detail`} param="workflowId" />} />
      <Route path="/teams/:sessionId" element={<LegacyRedirect to={(id) => `/workflows/new/${id}`} param="sessionId" />} />
      {/* v2 parity (spec v3-v2-parity P-8) — static paths before :params */}
      <Route path="/workforce" element={<RequireAuth><WorkforcePage /></RequireAuth>} />
      <Route path="/department-staff" element={<RequireAuth><DepartmentStaffPage /></RequireAuth>} />
      <Route path="/workforce/org-chart" element={<RequireAuth><WorkforceOrgChartPage /></RequireAuth>} />
      <Route path="/workforce/:workerId" element={<RequireAuth><WorkforceWorkerPage /></RequireAuth>} />
      {/* Thiết bị (v3-overnight-fe-device R-2): máy người dùng đã liên kết. */}
      <Route path="/devices" element={<RequireAuth><DevicesPage /></RequireAuth>} />
      <Route path="/skill-type-proposals" element={<RequireAuth><SkillTypeProposalsPage /></RequireAuth>} />
      <Route path="/approvals" element={<RequireAuth><ApprovalsPage /></RequireAuth>} />
      <Route path="/tasks" element={<RequireAuth><TasksPage /></RequireAuth>} />
      <Route path="/audit" element={<RequireAuth><AuditPage /></RequireAuth>} />
      <Route path="/runs/:id/audit" element={<RequireAuth><AuditPage /></RequireAuth>} />
      <Route path="/templates" element={<RequireAuth><TemplatesPage /></RequireAuth>} />
      <Route path="/templates/:id/run" element={<RequireAuth><TemplatesRunPage /></RequireAuth>} />
      <Route path="/insights" element={<RequireAuth><InsightsPage /></RequireAuth>} />
      <Route path="/insights/:tab" element={<RequireAuth><InsightsTabRoute /></RequireAuth>} />
      <Route path="/recording-studio/:skillId" element={<RequireAuth><RecordingStudioPage /></RequireAuth>} />
      <Route path="/recording-studio/:skillId/recordings/:recordingId/review" element={<RequireAuth><RecordingStudioReviewPage /></RequireAuth>} />
      <Route path="/recording-studio/:skillId/recordings/:recordingId/edit" element={<RequireAuth><RecordingStudioEditPage /></RequireAuth>} />
      <Route path="/settings" element={<RequireAuth><SettingsPage /></RequireAuth>} />
      <Route path="/admin/users" element={<RequireAuth><AdminUsersPage /></RequireAuth>} />
      <Route path="/admin/rbac" element={<RequireAuth><AdminRbacPage /></RequireAuth>} />
      <Route path="/admin/policies" element={<RequireAuth><AdminPoliciesPage /></RequireAuth>} />
      {/* Tự duyệt + nhật ký (approval-policy-admin R-9/R-10): quyền auto_approval.admin. */}
      <Route path="/admin/auto-approval" element={<RequireAuth><AdminAutoApprovalPage /></RequireAuth>} />
      <Route path="/admin/auto-approval-log" element={<RequireAuth><AdminAutoApprovalLogPage /></RequireAuth>} />
      <Route path="/admin/departments" element={<RequireAuth><AdminDepartmentsPage /></RequireAuth>} />
      <Route path="/admin/tenants" element={<RequireAuth><AdminTenantsPage /></RequireAuth>} />
      <Route path="/admin/domains" element={<RequireAuth><AdminDomainsPage /></RequireAuth>} />
      <Route path="/admin/settings" element={<RequireAuth><AdminSettingsPage /></RequireAuth>} />
      {/* Kết nối hệ thống (mcp-enablement R-12): máy chủ + công cụ MCP, quyền mcp.admin. */}
      <Route path="/admin/mcp-servers" element={<RequireAuth><AdminMcpServersPage /></RequireAuth>} />
      {/* Năng lực & thẻ mô tả (capability-registry T-4b/R-3): quyền capabilities.admin. */}
      <Route path="/admin/capabilities" element={<RequireAuth><AdminCapabilitiesPage /></RequireAuth>} />
      {/* Bảng tra cứu (factory S1e TD-1976): masterdata gói nhân viên số, quyền admin_flags.manage. */}
      <Route path="/admin/reference-tables" element={<RequireAuth><AdminReferenceTablesPage /></RequireAuth>} />
      {/* Báo cáo của tôi (platform-feedback R-9): không có mục nav — vào từ panel "Báo lỗi". */}
      <Route path="/feedback" element={<RequireAuth><MyFeedbackPage /></RequireAuth>} />
      <Route path="/feedback/:feedbackId" element={<RequireAuth><MyFeedbackPage /></RequireAuth>} />
      {/* #1736: đường dẫn không có ⇒ trang "Không tìm thấy", KHÔNG âm thầm chuyển sang /workflows. */}
      <Route path="*" element={<RequireAuth><NotFoundPage /></RequireAuth>} />
    </Routes>
  );
}
