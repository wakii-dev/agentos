import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { LogIn } from 'lucide-react';
import { motion } from 'framer-motion';
import { HeroGradient, EmptyIllustration } from '@/components/foundation';
import { api } from '@/lib/api';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { fadeInUp } from '@/lib/motion';

const ENTRA_SSO_ENABLED = import.meta.env.VITE_ENTRA_SSO_ENABLED === 'true';

export default function LoginV2() {
  const intl = useIntl();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const reason = searchParams.get('reason');
  const rawNext = searchParams.get('next');
  const safeNext =
    rawNext && (rawNext === '/' || /^\/[^/\\]/.test(rawNext)) ? rawNext : null;
  const [username, setUsername] = useState('finance.lead');
  const [password, setPassword] = useState('demo');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const handleSSO = () => {
    window.location.href = '/api/auth/sso/entra';
  };

  const handleLocal = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.login(username, password);
      navigate(safeNext || '/dashboard', { replace: true });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      // Loop-guard surfaced from api.login when the account has no chain/tenant.
      setError(msg.includes('NO_TENANT_ASSIGNED')
        ? intl.formatMessage({ id: 'auth.no_tenant.body', defaultMessage: 'Tài khoản chưa được gán chuỗi (tenant). Vui lòng liên hệ quản trị viên.' })
        : msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <HeroGradient variant="full" className="flex min-h-[100vh] items-center justify-center p-4 sm:p-6">
      <motion.div className="w-full max-w-sm" variants={fadeInUp} initial="hidden" animate="visible">
        {/* Brand Wordmark */}
        <div className="flex items-center justify-center gap-1 mb-8">
          <h1 className="text-[32px] leading-[1.15] font-bold tracking-[-0.02em]">
            AgentOps
          </h1>
          <span
            className="inline-block h-2 w-2 rounded-full"
            style={{ background: 'var(--accent)' }}
            aria-hidden
          />
        </div>

        {/* Illustration */}
        <div className="flex justify-center mb-6">
          <EmptyIllustration variant="grid" size={80} className="text-accent opacity-60" />
        </div>

        <Card className="border-line-soft" style={{ boxShadow: 'var(--depth-2)' }}>
          <CardContent className="space-y-4 pt-6">
            {reason === 'expired' && (
              <div
                role="status"
                className="rounded-md border px-3 py-2 text-[13px]"
                style={{ borderColor: 'var(--status-warn)', background: 'var(--status-warn-bg)' }}
              >
                <strong className="block font-semibold" style={{ color: 'var(--status-warn)' }}>
                  {intl.formatMessage({ id: 'auth.session.expired.title' })}
                </strong>
                <p className="m-0" style={{ color: 'var(--status-warn)' }}>
                  {intl.formatMessage({ id: 'auth.session.expired.body' })}
                </p>
              </div>
            )}

            {reason === 'tenant' && (
              <div
                role="status"
                className="rounded-md border px-3 py-2 text-[13px]"
                style={{ borderColor: 'var(--status-warn)', background: 'var(--status-warn-bg)' }}
              >
                <strong className="block font-semibold" style={{ color: 'var(--status-warn)' }}>
                  {intl.formatMessage({ id: 'auth.tenant.title', defaultMessage: 'Cần đăng nhập lại' })}
                </strong>
                <p className="m-0" style={{ color: 'var(--status-warn)' }}>
                  {intl.formatMessage({ id: 'auth.tenant.body', defaultMessage: 'Phiên cũ thiếu thông tin chuỗi (tenant). Vui lòng đăng nhập lại để cập nhật.' })}
                </p>
              </div>
            )}

            {ENTRA_SSO_ENABLED && (
              <>
                <Button
                  className="w-full gap-2 font-medium"
                  onClick={handleSSO}
                  style={{ background: 'var(--brand)', color: 'var(--brand-ink)' }}
                >
                  <LogIn size={16} strokeWidth={1.5} />
                  {intl.formatMessage({ id: 'login.sso' })}
                </Button>
                <p className="text-[13px] text-muted-foreground text-center">
                  {intl.formatMessage({ id: 'login.ssoDescription' })}
                </p>
                <div className="relative my-4">
                  <div className="absolute inset-0 flex items-center">
                    <span className="w-full border-t border-line-soft" />
                  </div>
                  <div className="relative flex justify-center text-[11px] uppercase tracking-[0.04em]">
                    <span className="bg-paper px-2 text-muted-foreground">
                      {intl.formatMessage({ id: 'login.localFallback' })}
                    </span>
                  </div>
                </div>
              </>
            )}

            <form onSubmit={handleLocal} className="space-y-3">
              <div>
                <label className="text-[13px] font-medium mb-1 block" htmlFor="login-username">
                  {intl.formatMessage({ id: 'login.username' })}
                </label>
                <Input id="login-username" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
              </div>
              <div>
                <label className="text-[13px] font-medium mb-1 block" htmlFor="login-password">
                  {intl.formatMessage({ id: 'login.password' })}
                </label>
                <Input id="login-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
              {error && (
                <p className="text-[13px]" style={{ color: 'var(--status-err)' }}>{error}</p>
              )}
              <Button
                type="submit"
                className="w-full font-medium"
                disabled={busy}
                style={{ background: 'var(--accent)', color: 'var(--accent-ink)' }}
              >
                {busy ? intl.formatMessage({ id: 'login.submitting' }) : intl.formatMessage({ id: 'login.submit' })}
              </Button>
            </form>

            <p className="text-[11px] text-muted-foreground">
              {intl.formatMessage({ id: 'login.devHint' })}: <code className="font-mono">finance.lead</code> · <code className="font-mono">finance.approver</code> · <code className="font-mono">workflow.publisher</code>
            </p>
          </CardContent>
        </Card>
      </motion.div>
    </HeroGradient>
  );
}
