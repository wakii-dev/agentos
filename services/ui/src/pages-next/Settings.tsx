import { useEffect, useState } from 'react';
import { useIntl } from 'react-intl';
import { useMutation, useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { toast } from 'sonner';
import { Link } from 'react-router-dom';
import { Activity, Globe, Palette, Bell, Shield, User, ShieldCheck, ChevronRight, Store, Layers, ShieldHalf, SlidersHorizontal } from 'lucide-react';
import { Label } from '@/components/ui/label';
import { ShellCard } from '@/components/ui/shell-card';
import { Checkbox as ShadcnCheckbox } from '@/components/ui/checkbox';
import { PageHeader } from '@/components/composite/PageHeader';
import { SectionHeading } from '@/components/composite/SectionHeading';
import { StatusBadge } from '@/components/foundation';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { api } from '@/lib/api';
import { useTheme } from '@/lib/theme';
import { usePrefs } from '@/lib/prefs';
import { cn } from '@/lib/utils';
import { fadeInUp, stagger } from '@/lib/motion';

type ThemePref = 'auto' | 'light' | 'dark';

// Admin cross-links surfaced inside Settings for platform admins, so the
// tenant/domain/governance consoles are discoverable from here (they were only
// reachable via the Admin nav group). Each `to` MUST be a real route in App.tsx
// and is rendered ONLY when the user holds `platform.admin` (same gate as the
// AppShell admin nav). i18n labels reuse the existing shell.nav.admin.* keys.
const ADMIN_LINKS: Array<{ to: string; Icon: typeof Store; labelKey: string }> = [
  { to: '/admin/tenants', Icon: Store, labelKey: 'shell.nav.admin.tenants' },
  { to: '/admin/domains', Icon: Layers, labelKey: 'shell.nav.admin.domains' },
  { to: '/admin/rbac', Icon: ShieldHalf, labelKey: 'shell.nav.admin.rbac' },
  { to: '/admin/settings', Icon: SlidersHorizontal, labelKey: 'shell.nav.admin.settings' },
];

export default function SettingsV2() {
  const intl = useIntl();
  const { set: setTheme } = useTheme();
  const user = api.user();

  // ── Language & region ──────────────────────────────────────────────────
  const [locale, setLocale] = useState<'vi' | 'en'>(
    () => (localStorage.getItem('aops.locale') as 'vi' | 'en') || 'vi',
  );
  const [dateFormat, setDateFormat] = useState<string>(
    () => localStorage.getItem('aops.dateFormat') || 'dd/MM/yyyy',
  );
  const [timezone, setTimezone] = useState<string>(
    () => localStorage.getItem('aops.timezone') || 'Asia/Ho_Chi_Minh',
  );

  // ── Appearance ─────────────────────────────────────────────────────────
  const [themePref, setThemePref] = useState<ThemePref>(
    () => (localStorage.getItem('aops.themePref') as ThemePref) || 'auto',
  );
  const { density, reduceMotion, setDensity, setReduceMotion } = usePrefs();

  // ── Notifications ──────────────────────────────────────────────────────
  const [notifInApp, setNotifInApp] = useState(true);
  const [notifEmail, setNotifEmail] = useState(true);

  // Load saved channel prefs on mount so the toggles reflect server truth
  // (GET /me/notifications/channels). The response also carries `fptchat` — the
  // platform's REAL delivery channel — as a read-only org-level status block. The
  // user-toggleable prefs are in_app/email; teams/zalo are not surfaced (they are
  // not real channels). We persist teams/zalo as false to keep the PUT contract.
  const { data: channels } = useQuery({
    queryKey: ['me', 'notification-channels'],
    queryFn: () => api.getNotificationChannels(),
  });
  useEffect(() => {
    if (!channels) return;
    setNotifInApp(channels.in_app);
    setNotifEmail(channels.email);
  }, [channels]);
  const fptchat = channels?.fptchat;

  const saveChannels = useMutation({
    mutationFn: async (prefs: { inApp: boolean; email: boolean }) => {
      return api.updateNotificationChannels({ in_app: prefs.inApp, email: prefs.email, teams: false, zalo: false });
    },
    onSuccess: () => toast.success(intl.formatMessage({ id: 'settings.toast.saved' })),
    onError: () => toast.error(intl.formatMessage({ id: 'common.error' })),
  });

  // Identity provider truth for the Security panel (no fabricated MFA/SSO/session).
  const { data: identity } = useQuery({
    queryKey: ['me', 'identity'],
    queryFn: () => api.getIdentity(),
  });

  // ── Handlers ───────────────────────────────────────────────────────────
  const onLocale = (v: 'vi' | 'en') => {
    setLocale(v);
    localStorage.setItem('aops.locale', v);
    toast.info(intl.formatMessage({ id: 'settings.toast.reloadRequired' }));
  };
  const onDateFormat = (v: string) => {
    setDateFormat(v);
    localStorage.setItem('aops.dateFormat', v);
  };
  const onTimezone = (v: string) => {
    setTimezone(v);
    localStorage.setItem('aops.timezone', v);
  };
  const onThemePref = (v: ThemePref) => {
    setThemePref(v);
    localStorage.setItem('aops.themePref', v);
    if (v === 'auto') {
      localStorage.removeItem('aops.theme');
      const sys = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
      setTheme(sys);
    } else {
      setTheme(v);
    }
  };
  const onDensity = (v: string) => {
    setDensity(v as 'compact' | 'normal' | 'loose');
  };
  const onReduceMotion = (v: boolean) => {
    setReduceMotion(v);
  };
  const onNotifToggle = (kind: 'inApp' | 'email', v: boolean) => {
    if (kind === 'inApp') {
      setNotifInApp(v);
      saveChannels.mutate({ inApp: v, email: notifEmail });
    } else {
      setNotifEmail(v);
      saveChannels.mutate({ inApp: notifInApp, email: v });
    }
  };

  const userInitials = (user?.name ?? '?')
    .split(/\s+/)
    .map((p: string) => p[0] ?? '')
    .filter(Boolean)
    .slice(-2)
    .join('')
    .toUpperCase();

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'settings.title' })}
          subtitle={intl.formatMessage({ id: 'settings.subtitle' })}
        />
      </motion.div>

      <motion.div variants={fadeInUp} className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {/* Language & region */}
        <ShellCard className="space-y-4">
          <SectionHeading icon={Globe}>
            {intl.formatMessage({ id: 'settings.v2.lang.title' })}
          </SectionHeading>
          <Field label={intl.formatMessage({ id: 'settings.lang.locale' })} id="settings-locale">
            <Select value={locale} onValueChange={(v) => onLocale(v as 'vi' | 'en')}>
              <SelectTrigger id="settings-locale">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="vi">{intl.formatMessage({ id: 'settings.lang.vi', defaultMessage: 'Tiếng Việt' })}</SelectItem>
                <SelectItem value="en">{intl.formatMessage({ id: 'settings.lang.en', defaultMessage: 'English' })}</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          <Field label={intl.formatMessage({ id: 'settings.lang.dateFormat' })} id="settings-dateformat">
            <Select value={dateFormat} onValueChange={onDateFormat}>
              <SelectTrigger id="settings-dateformat">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="dd/MM/yyyy">dd/MM/yyyy</SelectItem>
                <SelectItem value="yyyy-MM-dd">yyyy-MM-dd</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          <Field label={intl.formatMessage({ id: 'settings.lang.timezone' })} id="settings-tz">
            <Select value={timezone} onValueChange={onTimezone}>
              <SelectTrigger id="settings-tz">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="Asia/Ho_Chi_Minh">Asia/Ho_Chi_Minh (UTC+7)</SelectItem>
                <SelectItem value="Asia/Bangkok">Asia/Bangkok (UTC+7)</SelectItem>
                <SelectItem value="Asia/Singapore">Asia/Singapore (UTC+8)</SelectItem>
                <SelectItem value="Asia/Tokyo">Asia/Tokyo (UTC+9)</SelectItem>
                <SelectItem value="Asia/Kolkata">Asia/Kolkata (UTC+5:30)</SelectItem>
                <SelectItem value="Europe/London">Europe/London (UTC+0/+1)</SelectItem>
                <SelectItem value="America/New_York">America/New_York (UTC-5/-4)</SelectItem>
                <SelectItem value="America/Los_Angeles">America/Los_Angeles (UTC-8/-7)</SelectItem>
                <SelectItem value="UTC">UTC</SelectItem>
              </SelectContent>
            </Select>
          </Field>
        </ShellCard>

        {/* Appearance */}
        <ShellCard className="space-y-4">
          <SectionHeading icon={Palette}>{intl.formatMessage({ id: 'settings.v2.appearance.title' })}</SectionHeading>
          <Field
            label={intl.formatMessage({ id: 'settings.appearance.theme' })}
            help={intl.formatMessage({ id: 'settings.appearance.themeHelp' })}
            id="settings-theme"
          >
            <Select value={themePref} onValueChange={(v) => onThemePref(v as ThemePref)}>
              <SelectTrigger id="settings-theme">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="auto">{intl.formatMessage({ id: 'settings.appearance.themeAuto' })}</SelectItem>
                <SelectItem value="light">{intl.formatMessage({ id: 'settings.appearance.themeLight' })}</SelectItem>
                <SelectItem value="dark">{intl.formatMessage({ id: 'settings.appearance.themeDark' })}</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          <Field label={intl.formatMessage({ id: 'settings.appearance.density' })} id="settings-density">
            {/* Plain buttons (NOT <Button size="sm">): the shadcn Button forces a
                fixed h-9 + whitespace-nowrap, so the long Vietnamese labels
                ("Dày đặc (cho power user)") overflowed their 1/3 grid cell and
                OVERLAPPED neighbours. These allow the label to wrap (whitespace-
                normal + leading-tight) and grow vertically (min-h, items-stretch),
                so all three densities render cleanly with no overlap. */}
            <div role="group" className="grid grid-cols-3 items-stretch gap-1 rounded-md border border-line p-1">
              {(['compact', 'normal', 'loose'] as const).map((d) => (
                <button
                  key={d}
                  type="button"
                  aria-pressed={density === d}
                  onClick={() => onDensity(d)}
                  className={cn(
                    'flex min-h-9 min-w-0 items-center justify-center rounded px-2 py-1.5 text-center text-xs font-medium leading-tight',
                    'whitespace-normal break-words transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    density === d ? 'bg-accent text-accent-ink shadow-1' : 'text-muted-foreground hover:text-ink',
                  )}
                >
                  {intl.formatMessage({ id: `settings.appearance.density${d.charAt(0).toUpperCase() + d.slice(1)}` })}
                </button>
              ))}
            </div>
          </Field>
          <Checkbox checked={reduceMotion} onChange={onReduceMotion}>
            {intl.formatMessage({ id: 'settings.appearance.reduceMotion' })}
          </Checkbox>
        </ShellCard>

        {/* Notifications */}
        <ShellCard className="space-y-4">
          <SectionHeading icon={Bell}>{intl.formatMessage({ id: 'settings.v2.notif.title' })}</SectionHeading>
          <div className="space-y-2">
            <p className="rounded-md bg-bg px-2.5 py-2 text-xs text-muted-foreground" data-testid="settings-notif-delivery-note">
              {intl.formatMessage({ id: 'settings.notif.deliveryNote' })}
            </p>
            <Checkbox checked={notifInApp} onChange={(v) => onNotifToggle('inApp', v)}>
              {intl.formatMessage({ id: 'settings.notif.inApp' })}
            </Checkbox>
            <Checkbox checked={notifEmail} onChange={(v) => onNotifToggle('email', v)}>
              {intl.formatMessage({ id: 'settings.notif.email' })}
            </Checkbox>
            {/* FPT Chat is the platform's REAL delivery channel (org integration,
                not a user toggle). We show its actual status truthfully instead of
                the old fake "coming soon" Teams/Zalo placeholders. */}
            <div
              className="flex items-center justify-between gap-3 rounded-md border border-line-soft px-2.5 py-2"
              data-testid="settings-notif-fptchat"
            >
              <div className="min-w-0">
                <div className="text-sm font-medium">
                  {intl.formatMessage({ id: 'settings.notif.fptchat' })}
                </div>
                <div className="text-xs text-muted-foreground">
                  {intl.formatMessage({ id: 'settings.notif.fptchatDesc' })}
                </div>
              </div>
              {fptchat ? (
                <StatusBadge
                  status={fptchat.enabled && fptchat.configured ? 'ok' : fptchat.enabled ? 'warn' : 'neutral'}
                  size="sm"
                  label={intl.formatMessage({
                    id: fptchat.enabled && fptchat.configured
                      ? 'settings.notif.fptchatOn'
                      : fptchat.enabled
                        ? 'settings.notif.fptchatNotConfigured'
                        : 'settings.notif.fptchatOff',
                  })}
                />
              ) : (
                <StatusBadge status="neutral" size="sm" label={intl.formatMessage({ id: 'common.loading' })} />
              )}
            </div>
          </div>
        </ShellCard>

        {/* Security — HONEST state only. AgentOps delegates auth to Keycloak and
            exposes NO MFA/SSO/active-session data of its own, so we never display
            fabricated "Enabled / Active / 3 devices" badges. Instead each row says
            it is managed in the IdP and links to the real account console (when an
            external IdP is in use). In dev-auth there is no IdP → "not available". */}
        <ShellCard className="space-y-4" data-testid="settings-security-section">
          <SectionHeading icon={Shield}>{intl.formatMessage({ id: 'settings.v2.security.title' })}</SectionHeading>
          {identity?.provider === 'dev' ? (
            <p className="text-sm text-muted-foreground" data-testid="settings-security-dev">
              {intl.formatMessage({ id: 'settings.security.devAuthNote' })}
            </p>
          ) : (
            <>
              <SecurityRow
                title={intl.formatMessage({ id: 'settings.security.mfaTitle' })}
                desc={intl.formatMessage({ id: 'settings.security.mfaDesc' })}
                badge={intl.formatMessage({ id: 'settings.security.managedBadge' })}
              />
              <Divider />
              <SecurityRow
                title={intl.formatMessage({ id: 'settings.security.ssoTitle' })}
                desc={intl.formatMessage({ id: 'settings.security.ssoDesc' })}
                badge={intl.formatMessage({ id: 'settings.security.managedBadge' })}
              />
              <Divider />
              <SecurityRow
                title={intl.formatMessage({ id: 'settings.security.devicesTitle' })}
                desc={intl.formatMessage({ id: 'settings.security.devicesManagedDesc' })}
                action={
                  identity?.account_url ? (
                    <a
                      href={identity.account_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      data-testid="settings-security-idp-link"
                      className="text-sm font-medium text-accent hover:underline"
                    >
                      {intl.formatMessage({ id: 'settings.security.manageInKeycloak' })}
                    </a>
                  ) : undefined
                }
              />
            </>
          )}
        </ShellCard>
      </motion.div>

      {/* Profile */}
      <motion.div variants={fadeInUp}>
        <ShellCard className="space-y-4">
          <SectionHeading icon={User}>{intl.formatMessage({ id: 'settings.v2.profile.title' })}</SectionHeading>
          <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4">
            <div
              className="w-14 h-14 rounded-full grid place-items-center text-lg font-semibold"
              style={{ background: 'var(--accent)', color: 'var(--accent-ink)' }}
            >
              {userInitials || '?'}
            </div>
            <div className="space-y-1">
              <div className="text-lg font-semibold">{user?.name ?? '—'}</div>
              <div className="text-sm text-muted-foreground">
                {intl.formatMessage({ id: 'settings.profile.roles' })}:{' '}
                {(user?.roles ?? []).map((r: string) => (
                  <code key={r} className="text-xs px-1.5 py-0.5 rounded bg-bg ml-1">
                    {r}
                  </code>
                ))}
              </div>
              {user?.email && <div className="text-xs text-muted-foreground">{user.email}</div>}
            </div>
          </div>
        </ShellCard>
      </motion.div>

      {/* Administration — platform admins only (mirrors AppShell's role gate).
          Renders nothing for non-admins (no empty card). */}
      {user?.roles?.includes('platform.admin') && (
        <motion.div variants={fadeInUp} data-testid="settings-admin-section">
          <ShellCard className="space-y-4">
            <SectionHeading icon={ShieldCheck}>
              {intl.formatMessage({ id: 'settings.admin.title' })}
            </SectionHeading>
            <p className="text-sm text-muted-foreground">
              {intl.formatMessage({ id: 'settings.admin.subtitle' })}
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {ADMIN_LINKS.map(({ to, Icon, labelKey }) => (
                <Link
                  key={to}
                  to={to}
                  data-testid={`settings-admin-link-${to}`}
                  className="flex items-center gap-3 rounded-md border border-line bg-paper-2 px-3 py-2.5 text-sm font-medium hover:border-accent/50 hover:bg-[image:var(--gradient-hero-subtle)] focus:outline-none focus:ring-2 focus:ring-accent"
                >
                  <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="flex-1 truncate">{intl.formatMessage({ id: labelKey })}</span>
                  <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                </Link>
              ))}
            </div>
          </ShellCard>
        </motion.div>
      )}

      {/* Telemetry note */}
      <motion.div variants={fadeInUp}>
        <ShellCard className="space-y-4">
          <SectionHeading icon={Activity}>{intl.formatMessage({ id: 'settings.v2.telemetry.title' })}</SectionHeading>
          <p className="text-sm">{intl.formatMessage({ id: 'settings.telemetry.retention' })}</p>
          <p className="text-xs text-muted-foreground mt-1">
            {intl.formatMessage({ id: 'settings.telemetry.retentionNote' })}
          </p>
        </ShellCard>
      </motion.div>
    </motion.div>
  );
}

// ── Sub-components ───────────────────────────────────────────────────────

function Field({ label, help, children, id }: { label: string; help?: string; children: React.ReactNode; id?: string }) {
  return (
    <div className="space-y-1.5">
      <Label className="text-sm" htmlFor={id}>{label}</Label>
      {children}
      {help && <p className="text-xs text-muted-foreground">{help}</p>}
    </div>
  );
}

function Checkbox({
  checked,
  onChange,
  disabled,
  children,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <label
      className={cn(
        'flex items-center gap-2 text-sm cursor-pointer',
        disabled && 'opacity-50 cursor-not-allowed',
      )}
    >
      <ShadcnCheckbox
        checked={checked}
        disabled={disabled}
        onCheckedChange={(v) => onChange(v === true)}
      />
      <span>{children}</span>
    </label>
  );
}

function SecurityRow({
  title,
  desc,
  badge,
  action,
}: {
  title: string;
  desc: string;
  badge?: string;
  action?: React.ReactNode;
}) {
  // Badge is always rendered neutral: the platform exposes NO authoritative
  // MFA/SSO/session state, so we never imply an "ok / enabled" status here. The
  // badge text itself ("Managed in Keycloak") is the honest signal.
  return (
    <div className="flex items-center justify-between gap-3">
      <div className="min-w-0">
        <div className="text-sm font-semibold">{title}</div>
        <div className="text-xs text-muted-foreground">{desc}</div>
      </div>
      {badge && <StatusBadge status="neutral" label={badge} size="sm" />}
      {action}
    </div>
  );
}

function Divider() {
  return <hr className="border-line-soft" />;
}
