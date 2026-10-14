import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { type ReactNode } from "react";
import { api } from "@/lib/api";
import { AppShell } from "@/components/AppShell";
import { LoginPage } from "@/pages/Login";
import { OverviewPage } from "@/pages/Overview";
import { WorkflowsPage } from "@/pages/Workflows";
import { WorkflowDetailPage } from "@/pages/WorkflowDetail";
import { RunResultPage } from "@/pages/RunResult";
import { RunsPage } from "@/pages/Runs";
import { SessionsPage } from "@/pages/Sessions";
import { TeamCreatePage } from "@/pages/TeamCreate";
import { ActivatedWorkflowDetailPage } from "@/pages/ActivatedWorkflowDetail";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { KbChatPage } from "@/pages/KbChat";
import { KbAdminPage } from "@/pages/KbAdmin";
import { GuardAdminPage } from "@/pages/GuardAdmin";

/** Chặn truy cập khi chưa đăng nhập (auth default-DENY — spec R-8). */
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
      <Route path="/teams" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
      <Route path="/teams/new" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
      <Route path="/teams/workflows/:workflowId" element={<RequireAuth><ActivatedWorkflowDetailPage /></RequireAuth>} />
      {/* Draft/session mở theo URL (khôi phục khi refresh + Back/Forward) — pattern như /workflows/:id. */}
      <Route path="/teams/:sessionId" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
      <Route path="*" element={<Navigate to="/workflows" replace />} />
    </Routes>
  );
}
