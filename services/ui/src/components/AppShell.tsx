import { useEffect, useRef, useState, type ReactNode } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { useQuery } from '@tanstack/react-query';
import {
  Bell,
  Boxes,
  Briefcase,
  Building2,
  Check,
  ChevronDown,
  CheckSquare,
  Clock,
  Gauge,
  History,
  KeyRound,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  Target,
  Moon,
  Network,
  Search,
  Settings,
  ShieldCheck,
  ShieldHalf,
  SlidersHorizontal,
  Sparkles,
  Store,
  Sun,
  TrendingUp,
  Users,
  UsersRound,
  type LucideIcon,
} from 'lucide-react';
import { api } from '@/lib/api';
import { useTenant, type Tenant } from '@/lib/tenant';
import { useTheme } from '@/lib/theme';
import { cn } from '@/lib/utils';
import { LiveDot } from '@/components/foundation';
import { ConfirmDialog } from '@/components/composite/ConfirmDialog';
import { ChatSidebar } from './ai/ChatSidebar';
import { UpdateBanner } from './UpdateBanner';

interface NavItem {
  to: string;
  Icon: LucideIcon;
  labelKey: string;
  badge?: 'pending';
}

const PRIMARY: NavItem[] = [
  { to: '/dashboard', Icon: LayoutDashboard, labelKey: 'shell.nav.home' },
  { to: '/workflows', Icon: Briefcase, labelKey: 'shell.nav.templates' },
  { to: '/runs', Icon: Clock, labelKey: 'shell.nav.runs' },
  { to: '/value', Icon: TrendingUp, labelKey: 'shell.nav.value' },
  { to: '/insights/bottlenecks', Icon: Gauge, labelKey: 'shell.nav.bottlenecks' },
  { to: '/insights/goals', Icon: Target, labelKey: 'shell.nav.goals' },
  { to: '/approvals', Icon: CheckSquare, labelKey: 'shell.nav.approvals', badge: 'pending' },
  { to: '/audit', Icon: History, labelKey: 'shell.nav.audit' },
  { to: '/sessions', Icon: KeyRound, labelKey: 'shell.nav.sessions' },
];

const ADVANCED: NavItem[] = [
  { to: '/teams', Icon: UsersRound, labelKey: 'shell.nav.teams' },
  { to: '/agents/org', Icon: Network, labelKey: 'shell.nav.agentOrg' },
  { to: '/agent-type-proposals', Icon: Boxes, labelKey: 'shell.nav.agentTypeProposals' },
  { to: '/settings', Icon: Settings, labelKey: 'shell.nav.settings' },
];

const ADMIN: NavItem[] = [
  { to: '/admin/users', Icon: Users, labelKey: 'shell.nav.admin.users' },
  { to: '/admin/policies', Icon: ShieldCheck, labelKey: 'shell.nav.admin.policies' },
  { to: '/admin/departments', Icon: Building2, labelKey: 'shell.nav.admin.departments' },
  { to: '/admin/tenants', Icon: Store, labelKey: 'shell.nav.admin.tenants' },
  { to: '/admin/domains', Icon: Layers, labelKey: 'shell.nav.admin.domains' },
  { to: '/admin/rbac', Icon: ShieldHalf, labelKey: 'shell.nav.admin.rbac' },
  { to: '/admin/settings', Icon: SlidersHorizontal, labelKey: 'shell.nav.admin.settings' },
];

export default function AppShell({ children }: { children: ReactNode }) {
  const intl = useIntl();
  const navigate = useNavigate();
  const location = useLocation();
  const { tenant, set: setTenant, tenants, metaFor } = useTenant();
  const { theme, toggle: toggleTheme } = useTheme();
  const meta = metaFor(tenant);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [tenantMenu, setTenantMenu] = useState(false);
  const [userMenu, setUserMenu] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [pendingTenant, setPendingTenant] = useState<Tenant | null>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const tenantMenuBtnRef = useRef<HTMLButtonElement>(null);
  const userMenuBtnRef = useRef<HTMLButtonElement>(null);
  const userMenuFirstItemRef = useRef<HTMLButtonElement>(null);

  // Close sidebar on route change (mobile)
  useEffect(() => setMobileOpen(false), [location.pathname]);

  // Close tenant menu on outside click
  useEffect(() => {
    const onClick = () => setTenantMenu(false);
    if (tenantMenu) {
      window.addEventListener('click', onClick);
      return () => window.removeEventListener('click', onClick);
    }
  }, [tenantMenu]);

  // Close user menu on outside click
  useEffect(() => {
    const onClick = () => setUserMenu(false);
    if (userMenu) {
      window.addEventListener('click', onClick);
      return () => window.removeEventListener('click', onClick);
    }
  }, [userMenu]);

  // Close dropdowns on Escape, returning focus to their trigger
  useEffect(() => {
    if (!tenantMenu && !userMenu) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (tenantMenu) {
        setTenantMenu(false);
        tenantMenuBtnRef.current?.focus();
      }
      if (userMenu) {
        setUserMenu(false);
        userMenuBtnRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [tenantMenu, userMenu]);

  // APG menu pattern: when the account menu opens, move focus INTO it (first
  // menuitem) so keyboard users land on an action, not stranded on the trigger.
  // Escape (above) closes + returns focus to the trigger — role="menu" now behaves.
  useEffect(() => {
    if (userMenu) userMenuFirstItemRef.current?.focus();
  }, [userMenu]);

  // Mobile sidebar focus trap
  useEffect(() => {
    if (!mobileOpen || !sidebarRef.current) return;
    const sidebar = sidebarRef.current;
    const focusable = sidebar.querySelectorAll<HTMLElement>(
      'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    first.focus();

    const trap = (e: KeyboardEvent) => {
      if (e.key !== 'Tab') return;
      if (e.shiftKey) {
        if (document.activeElement === first) { e.preventDefault(); last.focus(); }
      } else {
        if (document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    sidebar.addEventListener('keydown', trap);
    return () => sidebar.removeEventListener('keydown', trap);
  }, [mobileOpen]);

  // Pending approvals badge count
  const { data: pendingCount = 0 } = useQuery<number>({
    queryKey: ['approvals', 'pending-count'],
    queryFn: async () => {
      try {
        const list = await api.listApprovals('pending');
        return Array.isArray(list) ? list.length : 0;
      } catch {
        return 0;
      }
    },
    refetchInterval: 30_000,
  });

  const user = api.user();
  const userInitials = (user?.name ?? '?')
    .split(/\s+/)
    .map((p: string) => p[0] ?? '')
    .filter(Boolean)
    .slice(-2)
    .join('')
    .toUpperCase();

  const onLogout = () => {
    api.logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex bg-bg text-ink font-sans">
      {/* PWA new-version prompt (T4 — S15 SW upgrade flow) */}
      <UpdateBanner />

      {/* Scrim for mobile */}
      {mobileOpen && (
        <button
          aria-label={intl.formatMessage({ id: 'shell.closeMenu' })}
          className="md:hidden fixed inset-0 z-40 bg-black/40"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        ref={sidebarRef}
        aria-label={intl.formatMessage({ id: 'shell.sidebar.label' })}
        className={cn(
          'bg-[var(--glass)] backdrop-blur-xl border-r border-[var(--glass-border)] px-4 py-5 overflow-y-auto',
          'shrink-0',
          'md:sticky md:top-0 md:h-screen md:w-[260px]',
          'fixed inset-y-0 left-0 z-50 w-[280px]',
          mobileOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0',
        )}
        style={{ transition: 'transform var(--t-base)' }}
      >
        <div className="flex items-center gap-3 mb-6">
          <div
            className="w-9 h-9 rounded-md grid place-items-center text-white font-bold"
            style={{ background: 'var(--brand)', color: 'var(--brand-ink)' }}
          >
            {meta.logo}
          </div>
          <div className="min-w-0">
            <div className="font-bold text-base leading-tight">{meta.display_name}</div>
            <div className="text-[11px] text-muted-foreground uppercase tracking-wider truncate">{meta.sub_label}</div>
          </div>
        </div>

        <nav className="flex flex-col gap-0.5">
          {PRIMARY.map((item) => (
            <SidebarLink key={item.to} item={item} intl={intl} badge={item.badge === 'pending' ? pendingCount : undefined} />
          ))}
          <div className="text-[11px] text-muted-foreground uppercase tracking-widest px-3 pt-4 pb-2">
            {intl.formatMessage({ id: 'shell.nav.advanced' })}
          </div>
          {ADVANCED.map((item) => (
            <SidebarLink key={item.to} item={item} intl={intl} />
          ))}
          {user?.roles?.includes('platform.admin') && (
            <>
              <div className="text-[11px] text-muted-foreground uppercase tracking-widest px-3 pt-4 pb-2">
                {intl.formatMessage({ id: 'shell.nav.admin' })}
              </div>
              {ADMIN.map((item) => (
                <SidebarLink key={item.to} item={item} intl={intl} />
              ))}
            </>
          )}
        </nav>
      </aside>

      {/* Main */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Topbar */}
        <div className="bg-[var(--glass)] backdrop-blur-xl border-b border-[var(--glass-border)] px-4 md:px-6 py-3 flex items-center gap-3 md:gap-4 sticky top-0 z-30">
          <button
            className="md:hidden w-9 h-9 rounded-md border border-line bg-paper-2 grid place-items-center"
            onClick={() => setMobileOpen(true)}
            aria-label={intl.formatMessage({ id: 'shell.openMenu' })}
          >
            <Menu className="h-4 w-4" />
          </button>

          <button
            type="button"
            className="flex-1 max-w-[540px] flex items-center gap-2 pl-3 pr-3 py-2 rounded-md border border-line bg-paper-2 text-sm text-muted-foreground focus:outline-none focus:ring-2 focus:ring-accent text-left hover:border-accent/50 hover:bg-[image:var(--gradient-hero-subtle)]"
            onClick={() => {
              window.dispatchEvent(new CustomEvent('agentops:open-palette'));
            }}
          >
            <Search className="h-4 w-4 shrink-0" aria-hidden />
            <span className="flex-1 truncate">
              {intl.formatMessage({ id: 'shell.search.placeholder' })}
            </span>
            <kbd className="text-[11px] text-muted-foreground px-1.5 py-0.5 rounded border border-line-soft bg-paper">⌘K</kbd>
          </button>

          <div className="flex-1" />

          {/* AI Assistant toggle */}
          <button
            onClick={() => setChatOpen(v => !v)}
            aria-label={intl.formatMessage({ id: 'shell.aiAssistant' })}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-[13px] font-medium text-accent-ink bg-accent"
            style={{
              boxShadow: 'var(--glow-ai)',
              transition: 'var(--t-base)',
            }}
          >
            <Sparkles size={14} strokeWidth={1.5} />
          </button>

          {/* Theme toggle */}
          <button
            onClick={toggleTheme}
            aria-label={intl.formatMessage({ id: theme === 'dark' ? 'shell.theme.toLight' : 'shell.theme.toDark' })}
            className="w-9 h-9 rounded-md border border-line bg-paper-2 grid place-items-center hover:bg-accent-soft hover:border-accent/50"
            style={{ transition: 'var(--t-base)' }}
          >
            {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>

          {/* Tenant switcher */}
          <div className="relative" onClick={(e) => e.stopPropagation()}>
            <button
              ref={tenantMenuBtnRef}
              onClick={() => setTenantMenu((v) => !v)}
              className="flex items-center gap-2 px-3 py-1.5 border border-line rounded-full bg-paper-2 text-xs hover:border-accent/50"
              style={{ transition: 'var(--t-base)' }}
            >
              <span
                className="w-3.5 h-3.5 rounded-full"
                style={{ background: meta.brand_color || 'var(--brand)' }}
              />
              <span className="hidden sm:inline">{meta.sub_label.split(' · ')[1] ?? meta.sub_label}</span>
              <ChevronDown className="h-3 w-3 opacity-50" />
            </button>
            {tenantMenu && (
              <div className="absolute right-0 top-full mt-1.5 min-w-[240px] rounded-md border border-line bg-paper shadow-overlay p-1.5 z-40">
                {tenants.map((m) => {
                  const active = m.slug === tenant;
                  return (
                    <button
                      key={m.slug}
                      onClick={() => {
                        if (m.slug !== tenant) {
                          setPendingTenant(m.slug);
                        }
                        setTenantMenu(false);
                      }}
                      className={cn(
                        'flex items-center gap-2.5 w-full px-3 py-2 rounded text-sm text-left',
                        active ? 'bg-brand-soft' : 'hover:bg-bg',
                      )}
                      style={{ transition: 'var(--t-base)' }}
                    >
                      <span
                        className="w-5 h-5 rounded-full grid place-items-center text-[11px] font-bold text-white"
                        style={{ background: m.brand_color || 'var(--brand)' }}
                      >
                        {m.logo}
                      </span>
                      <div className="flex-1 min-w-0">
                        <div className="text-sm font-semibold leading-tight">{m.display_name}</div>
                        <div className="text-[11px] text-muted-foreground truncate">{m.sub_label}</div>
                      </div>
                      {active && <Check className="h-4 w-4 text-accent" />}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Bell */}
          <div aria-live="polite" className="relative">
            <button
              className="relative w-9 h-9 rounded-md border border-line bg-paper-2 grid place-items-center hover:bg-accent-soft hover:border-accent/50"
              aria-label={intl.formatMessage({ id: 'shell.notifications.count' }, { n: pendingCount })}
              style={{ transition: 'var(--t-base)' }}
            >
              <Bell className="h-4 w-4" />
              {pendingCount > 0 && (
                <span className="absolute top-1.5 right-1.5">
                  <LiveDot pulse />
                </span>
              )}
            </button>
            {pendingCount > 0 && (
              <span className="sr-only">
                {intl.formatMessage({ id: 'shell.notifications.count' }, { n: pendingCount })}
              </span>
            )}
          </div>

          {/* User menu */}
          <div className="relative" onClick={(e) => e.stopPropagation()}>
            <button
              ref={userMenuBtnRef}
              onClick={() => setUserMenu((v) => !v)}
              className="flex items-center gap-2 pl-1 pr-2 py-1 border border-line rounded-full bg-paper-2 hover:border-accent/50"
              style={{ transition: 'var(--t-base)' }}
              aria-haspopup="menu"
              aria-expanded={userMenu}
              aria-label={intl.formatMessage({ id: 'shell.user.menu' })}
            >
              <div
                className="w-7 h-7 rounded-full grid place-items-center text-xs font-semibold shrink-0"
                style={{ background: 'var(--accent)', color: 'var(--accent-ink)' }}
              >
                {userInitials || '?'}
              </div>
              <span className="hidden sm:inline text-xs font-medium truncate max-w-[180px]">
                {user?.name ?? intl.formatMessage({ id: 'shell.user.guest' })}
              </span>
              <Menu className="h-4 w-4 opacity-60 shrink-0" />
            </button>
            {userMenu && (
              <div
                role="menu"
                className="absolute right-0 top-full mt-1.5 min-w-[220px] rounded-md border border-line bg-paper shadow-overlay p-1.5 z-40"
              >
                <div className="px-3 py-2 mb-1 border-b border-line-soft">
                  <div className="text-sm font-semibold leading-tight truncate">
                    {user?.name ?? intl.formatMessage({ id: 'shell.user.guest' })}
                  </div>
                  <div className="text-[11px] text-muted-foreground truncate">
                    {intl.formatMessage({ id: 'tenant.brandingLabel' })}: {meta.display_name}
                  </div>
                </div>
                <button
                  ref={userMenuFirstItemRef}
                  role="menuitem"
                  onClick={() => {
                    setUserMenu(false);
                    onLogout();
                  }}
                  className="flex items-center gap-2.5 w-full px-3 py-2 rounded text-sm text-left text-status-err hover:bg-bg"
                  style={{ transition: 'var(--t-base)' }}
                >
                  <LogOut className="h-4 w-4" />
                  {intl.formatMessage({ id: 'shell.user.logout' })}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Content area */}
        <main className="flex-1 px-4 md:px-8 py-6 max-w-[1280px] w-full mx-auto" role="main">
          {children}
        </main>
      </div>

      <ChatSidebar open={chatOpen} onClose={() => setChatOpen(false)} />

      {/* D5: Tenant switch ConfirmDialog */}
      <ConfirmDialog
          open={pendingTenant !== null}
          onOpenChange={(open) => { if (!open) setPendingTenant(null); }}
          title={intl.formatMessage({ id: 'tenant.switch.confirm.title' })}
          description={intl.formatMessage({ id: 'tenant.switch.confirm.body' })}
          confirmLabel={intl.formatMessage({ id: 'tenant.switch.confirm.confirm' })}
          cancelLabel={intl.formatMessage({ id: 'tenant.switch.confirm.cancel' })}
          onConfirm={() => { if (pendingTenant) { setTenant(pendingTenant); setPendingTenant(null); } }}
        />
    </div>
  );
}

function SidebarLink({
  item,
  intl,
  badge,
}: {
  item: NavItem;
  intl: ReturnType<typeof useIntl>;
  badge?: number;
}) {
  return (
    <NavLink
      to={item.to}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-3 px-3 py-2.5 rounded-md text-sm',
          isActive
            ? 'bg-accent-soft font-semibold text-accent'
            : 'text-ink-2 hover:text-accent hover:bg-accent-soft',
        )
      }
      style={({ isActive }) => ({
        transition: 'var(--t-base)',
        ...(isActive ? { boxShadow: 'var(--glow-accent)' } : {}),
      })}
    >
      <item.Icon className="h-4 w-4 shrink-0" aria-hidden />
      <span className="flex-1">{intl.formatMessage({ id: item.labelKey })}</span>
      {badge !== undefined && badge > 0 && (
        <span
          className="text-[11px] font-semibold px-2 rounded-full bg-accent text-accent-ink"
        >
          {badge}
        </span>
      )}
    </NavLink>
  );
}
