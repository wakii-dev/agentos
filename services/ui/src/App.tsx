import React from 'react';
import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { api } from './lib/api';
import { queryClient } from './lib/queryClient';
import { TenantProvider } from './lib/tenant';
import { ThemeProvider } from './lib/theme';
import { PrefsProvider } from './lib/prefs';
import { I18nProvider } from './lib/i18n';
import { emitSpan, tenantId } from './lib/telemetry';
import AppShell from './components/AppShell';
import { AdminGuard } from './components/AdminGuard';
import { AppErrorBoundary } from './components/ErrorBoundary';
import { Toaster } from './components/ui/sonner';

const CommandPalette = React.lazy(() =>
  import('./components/composite/CommandPalette').then((m) => ({ default: m.CommandPalette })),
);

// Next-gen pages
const Login = React.lazy(() => import('./pages-next/Login'));
const Dashboard = React.lazy(() => import('./pages-next/Dashboard'));
const Templates = React.lazy(() => import('./pages-next/Templates'));
const Runs = React.lazy(() => import('./pages-next/Runs'));
const ValueDashboard = React.lazy(() => import('./pages-next/ValueDashboard'));
const RunDetail = React.lazy(() => import('./pages-next/RunDetail'));
const RunNew = React.lazy(() => import('./pages-next/RunNew'));
const Approvals = React.lazy(() => import('./pages-next/Approvals'));
const AgentTypeProposals = React.lazy(() => import('./pages-next/AgentTypeProposals'));
const Sessions = React.lazy(() => import('./pages-next/Sessions'));
const Settings = React.lazy(() => import('./pages-next/Settings'));
const AuditTimeline = React.lazy(() => import('./pages-next/AuditTimeline'));
// Builder + BuilderEntry (visual node-graph editor) retired in favour of the
// AI-native /teams flow. The /builder* routes now redirect to /teams; only the
// recording-studio sub-routes under /builder/agents/* remain (teach flow).
const AgentCatalog = React.lazy(() => import('./pages-next/AgentCatalog'));
const AgentOrg = React.lazy(() => import('./pages-next/AgentOrg'));
const TeamCreation = React.lazy(() => import('./pages-next/TeamCreation'));
const Teams = React.lazy(() => import('./pages-next/Teams'));
const RecordingStudio = React.lazy(() => import('./pages-next/builder/RecordingStudio'));
const RecordingReview = React.lazy(() => import('./pages-next/builder/RecordingReview'));
const StepEditor = React.lazy(() => import('./pages-next/builder/StepEditor'));
const HumanTasks = React.lazy(() => import('./pages-next/HumanTasks'));
const Bottlenecks = React.lazy(() => import('./pages-next/insights/Bottlenecks'));
const Goals = React.lazy(() => import('./pages-next/insights/Goals'));

// Admin pages
const AdminUsers = React.lazy(() => import('./pages-next/admin/Users'));
const AdminPolicies = React.lazy(() => import('./pages-next/admin/Policies'));
const AdminDepartments = React.lazy(() => import('./pages-next/admin/Departments'));
const AdminTenants = React.lazy(() => import('./pages-next/admin/Tenants'));
const AdminDomains = React.lazy(() => import('./pages-next/admin/Domains'));
const AdminRbac = React.lazy(() => import('./pages-next/admin/Rbac'));
const AdminSettings = React.lazy(() => import('./pages-next/admin/Settings'));

function Suspend({ children }: { children: React.ReactNode }) {
  return (
    <React.Suspense fallback={<SuspenseFallback />}>
      {children}
    </React.Suspense>
  );
}

function SuspenseFallback() {
  const intl = useIntl();
  return <div className="p-4 text-sm text-muted-foreground">{intl.formatMessage({ id: 'common.loading' })}</div>;
}

function Protected({ children }: { children: React.ReactNode }) {
  return api.isAuthed() ? <>{children}</> : <Navigate to="/login" replace />;
}

// Back-compat redirect: the workflows catalog moved from /templates → /workflows.
// Keeps old bookmarks / deep links alive (replace = no extra history entry).
// The :id param is forwarded so /templates/:id/run → /workflows/:id/run still lands
// on the run page. Verified against react-router v6 (<Navigate replace> — the v6
// successor to v5 <Redirect>; same pattern as /builder → /teams above).
function RedirectToWorkflowRun() {
  const { id } = useParams();
  return <Navigate to={`/workflows/${id}/run`} replace />;
}

function AppRoutes() {
  const authed = api.isAuthed();
  return (
    <Routes>
      <Route path="/login" element={<Suspend><Login /></Suspend>} />
      <Route path="/dashboard" element={<Protected><Suspend><Dashboard /></Suspend></Protected>} />
      <Route path="/workflows" element={<Protected><Suspend><Templates /></Suspend></Protected>} />
      <Route path="/templates" element={<Protected><Navigate to="/workflows" replace /></Protected>} />
      <Route path="/agents" element={<Protected><Suspend><AgentCatalog /></Suspend></Protected>} />
      <Route path="/agents/org" element={<Protected><Suspend><AgentOrg /></Suspend></Protected>} />
      <Route path="/runs" element={<Protected><Suspend><Runs /></Suspend></Protected>} />
      <Route path="/value" element={<Protected><Suspend><ValueDashboard /></Suspend></Protected>} />
      <Route path="/insights/bottlenecks" element={<Protected><Suspend><Bottlenecks /></Suspend></Protected>} />
      <Route path="/insights/goals" element={<Protected><Suspend><Goals /></Suspend></Protected>} />
      <Route path="/runs/:id" element={<Protected><Suspend><RunDetail /></Suspend></Protected>} />
      <Route path="/workflows/:id/run" element={<Protected><Suspend><RunNew /></Suspend></Protected>} />
      <Route path="/templates/:id/run" element={<Protected><RedirectToWorkflowRun /></Protected>} />
      <Route path="/approvals" element={<Protected><Suspend><Approvals /></Suspend></Protected>} />
      <Route path="/agent-type-proposals" element={<Protected><Suspend><AgentTypeProposals /></Suspend></Protected>} />
      <Route path="/sessions" element={<Protected><Suspend><Sessions /></Suspend></Protected>} />
      <Route path="/settings" element={<Protected><Suspend><Settings /></Suspend></Protected>} />
      <Route path="/runs/:id/audit" element={<Protected><Suspend><AuditTimeline /></Suspend></Protected>} />
      <Route path="/audit" element={<Protected><Suspend><AuditTimeline /></Suspend></Protected>} />
      {/* Retired: the visual node-graph builder. Redirect to the /teams flow. */}
      <Route path="/builder" element={<Protected><Navigate to="/teams" replace /></Protected>} />
      <Route path="/builder/:templateId" element={<Protected><Navigate to="/teams" replace /></Protected>} />
      <Route path="/builder/agents/:agentId/recording-studio" element={<Protected><Suspend><RecordingStudio /></Suspend></Protected>} />
      <Route path="/builder/agents/:agentId/recordings/:recordingId/review" element={<Protected><Suspend><RecordingReview /></Suspend></Protected>} />
      <Route path="/builder/agents/:agentId/recordings/:recordingId/edit" element={<Protected><Suspend><StepEditor /></Suspend></Protected>} />

      <Route path="/teams" element={<Protected><Suspend><Teams /></Suspend></Protected>} />
      <Route path="/teams/new" element={<Protected><Suspend><TeamCreation /></Suspend></Protected>} />
      <Route path="/tasks" element={<Protected><Suspend><HumanTasks /></Suspend></Protected>} />
      <Route path="/admin/users" element={<Protected><AdminGuard><Suspend><AdminUsers /></Suspend></AdminGuard></Protected>} />
      <Route path="/admin/policies" element={<Protected><AdminGuard><Suspend><AdminPolicies /></Suspend></AdminGuard></Protected>} />
      <Route path="/admin/departments" element={<Protected><AdminGuard><Suspend><AdminDepartments /></Suspend></AdminGuard></Protected>} />
      <Route path="/admin/tenants" element={<Protected><AdminGuard><Suspend><AdminTenants /></Suspend></AdminGuard></Protected>} />
      <Route path="/admin/domains" element={<Protected><AdminGuard><Suspend><AdminDomains /></Suspend></AdminGuard></Protected>} />
      <Route path="/admin/rbac" element={<Protected><AdminGuard><Suspend><AdminRbac /></Suspend></AdminGuard></Protected>} />
      <Route path="/admin/settings" element={<Protected><AdminGuard><Suspend><AdminSettings /></Suspend></AdminGuard></Protected>} />
      <Route path="*" element={<Navigate to={authed ? '/dashboard' : '/login'} replace />} />
    </Routes>
  );
}

function Shell() {
  const authed = api.isAuthed();
  const location = useLocation();
  const intl = useIntl();
  const isLogin = location.pathname === '/login';

  // Emit `page.view` span on every route change. No-op when telemetry is
  // disabled (global no-op tracer). See ADR-0004 + S13 E9.
  React.useEffect(() => {
    emitSpan('page.view', {
      'route.path': location.pathname,
      'route.search': location.search,
      'tenant.id': tenantId(),
    });
  }, [location.pathname, location.search]);

  if (!authed || isLogin) {
    return (
      <main id="main-content" className="min-h-screen bg-bg" role="main" tabIndex={-1}>
        <AppErrorBoundary>
          <AppRoutes />
        </AppErrorBoundary>
      </main>
    );
  }

  return (
    <>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[9999] focus:rounded focus:px-4 focus:py-2 focus:text-accent-ink focus:outline-none"
        style={{ background: 'var(--accent)' }}
      >
        {intl.formatMessage({ id: 'a11y.skipToContent', defaultMessage: 'Chuyển đến nội dung chính' })}
      </a>
      <React.Suspense fallback={null}>
        <CommandPalette />
      </React.Suspense>
      <AppShell>
        <div id="main-content" tabIndex={-1}>
          <AppErrorBoundary>
            <AppRoutes />
          </AppErrorBoundary>
        </div>
      </AppShell>
    </>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TenantProvider>
        <ThemeProvider>
          <PrefsProvider>
            <I18nProvider>
              <Shell />
              <Toaster richColors position="top-right" />
            </I18nProvider>
          </PrefsProvider>
        </ThemeProvider>
      </TenantProvider>
    </QueryClientProvider>
  );
}
