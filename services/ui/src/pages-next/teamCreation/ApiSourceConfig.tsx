// API fetch-source config panel (spec teams-new-api-fetch-source). Rendered ONLY for a
// fetch op whose source==="api". Edits the NON-secret request/auth config (folded into the
// fetch-source PATCH); the secret VALUE is sent separately to the vault via setFetchSecret
// and is NEVER echoed back (shows "•••• đã lưu"). No new mechanism — reuses the op params.
import { useCallback, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Save, KeyRound, Plus, Trash2, Info } from 'lucide-react';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { INPUT_CLS } from './opChainUi';
import type { SpecOperation } from '@/types/agent-spec';

const AUTH_TYPES = ['none', 'bearer', 'api_key', 'basic', 'oauth2_client_credentials', 'login_exchange'] as const;
// auth.type → the vault secret kind the secret field stores under.
const SECRET_KIND: Record<string, string> = {
  bearer: 'token', api_key: 'token', basic: 'basic_password',
  oauth2_client_credentials: 'client_secret', login_exchange: 'login_password',
};

type KV = { k: string; v: string };
const toKV = (o: unknown): KV[] =>
  o && typeof o === 'object' ? Object.entries(o as Record<string, unknown>).map(([k, v]) => ({ k, v: String(v) })) : [];
const fromKV = (rows: KV[]): Record<string, string> => {
  const o: Record<string, string> = {};
  for (const r of rows) if (r.k.trim()) o[r.k.trim()] = r.v;
  return o;
};

function KVEditor({ testid, rows, onChange, keyPh, valPh }: {
  testid: string; rows: KV[]; onChange: (r: KV[]) => void; keyPh: string; valPh: string;
}) {
  return (
    <div className="flex flex-col gap-1" data-testid={testid}>
      {rows.map((r, i) => (
        <div key={i} className="flex items-center gap-1">
          <input className={`${INPUT_CLS} w-28`} value={r.k} placeholder={keyPh}
            onChange={(e) => onChange(rows.map((x, j) => j === i ? { ...x, k: e.target.value } : x))} />
          <input className={`${INPUT_CLS} flex-1`} value={r.v} placeholder={valPh}
            onChange={(e) => onChange(rows.map((x, j) => j === i ? { ...x, v: e.target.value } : x))} />
          <Button type="button" size="sm" variant="ghost" className="h-7 w-7 p-0"
            onClick={() => onChange(rows.filter((_, j) => j !== i))} aria-label="remove-row">
            <Trash2 className="h-3 w-3" aria-hidden="true" />
          </Button>
        </div>
      ))}
      <button type="button" className="self-start text-[11px] text-accent hover:underline"
        onClick={() => onChange([...rows, { k: '', v: '' }])} data-testid={`${testid}-add`}>
        <Plus className="inline h-3 w-3" aria-hidden="true" /> <FormattedMessage id="api_config.addRow" defaultMessage="Thêm dòng" />
      </button>
    </div>
  );
}

export function ApiSourceConfig({ sessionId, agentId, op, onSaved }: {
  sessionId: string; agentId: string; op: SpecOperation; onSaved?: () => void;
}) {
  const intl = useIntl();
  const p = (op.params ?? {}) as Record<string, unknown>;
  const auth0 = (p.auth ?? {}) as Record<string, unknown>;
  const [url, setUrl] = useState(String(p.url ?? ''));
  const [method, setMethod] = useState(String(p.method ?? 'GET'));
  const [responseFormat, setResponseFormat] = useState(String(p.response_format ?? 'json'));
  const [recordPath, setRecordPath] = useState(String(p.record_path ?? ''));
  const [timeoutStr, setTimeoutStr] = useState(p.timeout_seconds != null ? String(p.timeout_seconds) : '');
  const [bodyStr, setBodyStr] = useState(p.body ? JSON.stringify(p.body, null, 2) : '');
  const [query, setQuery] = useState<KV[]>(toKV(p.query));
  const [headers, setHeaders] = useState<KV[]>(toKV(p.headers));
  const [authType, setAuthType] = useState(String(auth0.type ?? 'none'));
  const [headerName, setHeaderName] = useState(String(auth0.header_name ?? ''));
  const [tokenUrl, setTokenUrl] = useState(String(auth0.token_url ?? ''));
  const [clientId, setClientId] = useState(String(auth0.client_id ?? ''));
  const [scope, setScope] = useState(String(auth0.scope ?? ''));
  const [loginUrl, setLoginUrl] = useState(String(auth0.login_url ?? ''));
  const [username, setUsername] = useState(String(auth0.username ?? ''));
  const [tokenJsonPath, setTokenJsonPath] = useState(String(auth0.token_json_path ?? ''));
  const [secret, setSecret] = useState('');
  const [secretSaved, setSecretSaved] = useState(Boolean(auth0.secret_ref));
  const [saving, setSaving] = useState(false);
  const [savingSecret, setSavingSecret] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const saveConfig = useCallback(async () => {
    setSaving(true); setError(null);
    try {
      const auth: Record<string, unknown> = { type: authType };
      if (authType === 'api_key') auth.header_name = headerName;
      if (authType === 'basic') auth.username = username;
      if (authType === 'oauth2_client_credentials') { auth.token_url = tokenUrl; auth.client_id = clientId; if (scope) auth.scope = scope; }
      if (authType === 'login_exchange') { auth.login_url = loginUrl; auth.username = username; if (tokenJsonPath) auth.token_json_path = tokenJsonPath; }
      const config: Record<string, unknown> = {
        url, method, response_format: responseFormat,
        query: fromKV(query), headers: fromKV(headers), auth,
      };
      if (recordPath.trim()) config.record_path = recordPath.trim();
      if (timeoutStr.trim()) {
        const t = Number(timeoutStr);
        if (Number.isFinite(t) && t > 0) config.timeout_seconds = Math.round(t);
      }
      if ((method === 'POST' || method === 'PUT') && bodyStr.trim()) {
        try {
          config.body = JSON.parse(bodyStr);
        } catch {
          setError(intl.formatMessage({ id: 'api_config.bodyInvalid', defaultMessage: 'Body phải là JSON hợp lệ.' }));
          setSaving(false);
          return;
        }
      }
      await api.setFetchSource(sessionId, agentId, op.id, 'api', config);
      onSaved?.();
    } catch (e) { setError(formatApiError(e, intl)); } finally { setSaving(false); }
  }, [sessionId, agentId, op.id, url, method, responseFormat, recordPath, timeoutStr, bodyStr, query, headers,
    authType, headerName, username, tokenUrl, clientId, scope, loginUrl, tokenJsonPath, onSaved, intl]);

  const saveSecret = useCallback(async () => {
    const kind = SECRET_KIND[authType];
    if (!kind || !secret.trim()) return;
    setSavingSecret(true); setError(null);
    try {
      await api.setFetchSecret(sessionId, agentId, op.id, kind, secret);
      setSecret(''); setSecretSaved(true); onSaved?.();
    } catch (e) { setError(formatApiError(e, intl)); } finally { setSavingSecret(false); }
  }, [sessionId, agentId, op.id, authType, secret, onSaved, intl]);

  if (op.kind !== 'fetch' || String(p.source) !== 'api') return null;

  const needsSecret = authType !== 'none';
  const secretLabel = authType === 'basic' || authType === 'login_exchange'
    ? intl.formatMessage({ id: 'api_config.password', defaultMessage: 'Mật khẩu' })
    : authType === 'oauth2_client_credentials'
      ? intl.formatMessage({ id: 'api_config.clientSecret', defaultMessage: 'Client secret' })
      : intl.formatMessage({ id: 'api_config.token', defaultMessage: 'Token / API key' });

  return (
    <div className="mt-2 rounded-md border border-line-soft bg-paper-2/40 p-3 space-y-2.5" data-testid={`api-config-${agentId}-${op.id}`}>
      <div className="flex items-end gap-2 flex-wrap">
        <label className="flex flex-col gap-1 flex-1 min-w-[220px]">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.url" defaultMessage="URL" /></span>
          <input className={INPUT_CLS} data-testid="api-config-url" value={url} placeholder="https://api.example.com/v1/rows"
            onChange={(e) => setUrl(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1" htmlFor="api-config-method">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.method" defaultMessage="Method" /></span>
          <Select value={method} onValueChange={(v) => setMethod(v)}>
            <SelectTrigger id="api-config-method" className={INPUT_CLS} data-testid="api-config-method"><SelectValue /></SelectTrigger>
            <SelectContent>
              {['GET', 'POST', 'PUT'].map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}
            </SelectContent>
          </Select>
        </label>
      </div>

      <div className="flex items-end gap-2 flex-wrap">
        <label className="flex flex-col gap-1" htmlFor="api-config-format">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.format" defaultMessage="Định dạng phản hồi" /></span>
          <Select value={responseFormat} onValueChange={(v) => setResponseFormat(v)}>
            <SelectTrigger id="api-config-format" className={INPUT_CLS} data-testid="api-config-format"><SelectValue /></SelectTrigger>
            <SelectContent>
              {['json', 'csv', 'xlsx'].map((f) => <SelectItem key={f} value={f}>{f}</SelectItem>)}
            </SelectContent>
          </Select>
        </label>
        {responseFormat === 'json' && (
          <label className="flex flex-col gap-1 flex-1 min-w-[180px]">
            <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.recordPath" defaultMessage="Đường dẫn tới mảng dữ liệu (record_path)" /></span>
            <input className={INPUT_CLS} data-testid="api-config-record-path" value={recordPath} placeholder="data.rows"
              onChange={(e) => setRecordPath(e.target.value)} />
          </label>
        )}
        <label className="flex flex-col gap-1">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.timeout" defaultMessage="Timeout (giây)" /></span>
          <input className={`${INPUT_CLS} w-24`} data-testid="api-config-timeout" inputMode="numeric" value={timeoutStr}
            placeholder="30" onChange={(e) => setTimeoutStr(e.target.value)} />
        </label>
      </div>

      {(method === 'POST' || method === 'PUT') && (
        <label className="flex flex-col gap-1">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.body" defaultMessage="Body (JSON)" /></span>
          <textarea className={`${INPUT_CLS} h-20 font-mono`} data-testid="api-config-body" value={bodyStr}
            placeholder='{"key": "value"}' onChange={(e) => setBodyStr(e.target.value)} />
        </label>
      )}

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div className="space-y-1">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.query" defaultMessage="Tham số query" /></span>
          <KVEditor testid="api-config-query" rows={query} onChange={setQuery}
            keyPh={intl.formatMessage({ id: 'api_config.key', defaultMessage: 'khoá' })}
            valPh={intl.formatMessage({ id: 'api_config.value', defaultMessage: 'giá trị' })} />
        </div>
        <div className="space-y-1">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.headers" defaultMessage="Headers" /></span>
          <KVEditor testid="api-config-headers" rows={headers} onChange={setHeaders}
            keyPh={intl.formatMessage({ id: 'api_config.key', defaultMessage: 'khoá' })}
            valPh={intl.formatMessage({ id: 'api_config.value', defaultMessage: 'giá trị' })} />
        </div>
      </div>

      {/* ── Auth ── */}
      <div className="rounded-md border border-dashed border-line-soft/80 p-2 space-y-2">
        <label className="flex flex-col gap-1" htmlFor="api-config-auth-type">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="api_config.auth" defaultMessage="Xác thực" /></span>
          <Select value={authType} onValueChange={(v) => { setAuthType(v); setSecretSaved(false); }}>
            <SelectTrigger id="api-config-auth-type" className={INPUT_CLS} data-testid="api-config-auth-type"><SelectValue /></SelectTrigger>
            <SelectContent>
              {AUTH_TYPES.map((t) => (
                <SelectItem key={t} value={t}>{intl.formatMessage({ id: `api_config.auth.${t}`, defaultMessage: t })}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>

        {authType === 'api_key' && (
          <input className={INPUT_CLS} data-testid="api-config-header-name" value={headerName} placeholder="X-API-Key"
            onChange={(e) => setHeaderName(e.target.value)} />
        )}
        {(authType === 'basic' || authType === 'login_exchange') && (
          <input className={INPUT_CLS} data-testid="api-config-username" value={username}
            placeholder={intl.formatMessage({ id: 'api_config.username', defaultMessage: 'Tên đăng nhập' })}
            onChange={(e) => setUsername(e.target.value)} />
        )}
        {authType === 'oauth2_client_credentials' && (
          <>
            <input className={INPUT_CLS} data-testid="api-config-token-url" value={tokenUrl} placeholder="https://auth.example.com/oauth/token"
              onChange={(e) => setTokenUrl(e.target.value)} />
            <input className={INPUT_CLS} data-testid="api-config-client-id" value={clientId} placeholder="client_id"
              onChange={(e) => setClientId(e.target.value)} />
            <input className={INPUT_CLS} value={scope} placeholder={intl.formatMessage({ id: 'api_config.scope', defaultMessage: 'scope (tuỳ chọn)' })}
              onChange={(e) => setScope(e.target.value)} />
          </>
        )}
        {authType === 'login_exchange' && (
          <>
            <input className={INPUT_CLS} data-testid="api-config-login-url" value={loginUrl} placeholder="https://api.example.com/auth/login"
              onChange={(e) => setLoginUrl(e.target.value)} />
            <input className={INPUT_CLS} value={tokenJsonPath} placeholder={intl.formatMessage({ id: 'api_config.tokenPathPlaceholder', defaultMessage: 'token (đường dẫn tới token trong phản hồi)' })}
              onChange={(e) => setTokenJsonPath(e.target.value)} />
          </>
        )}

        {needsSecret && (
          <div className="flex items-end gap-1.5">
            <label className="flex flex-col gap-1 flex-1">
              <span className="text-[10px] uppercase tracking-wide text-muted-foreground">{secretLabel}</span>
              <input className={INPUT_CLS} type="password" data-testid="api-config-secret" value={secret} autoComplete="off"
                placeholder={secretSaved ? intl.formatMessage({ id: 'api_config.secretSavedPlaceholder', defaultMessage: '•••••••• (đã lưu)' }) : ''}
                onChange={(e) => setSecret(e.target.value)} />
            </label>
            <Button type="button" size="sm" variant="outline" className="h-8 text-xs" data-testid="api-config-save-secret"
              disabled={savingSecret || !secret.trim()} onClick={() => void saveSecret()}>
              {savingSecret ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />}
              <span className="ml-1"><FormattedMessage id="api_config.saveSecret" defaultMessage="Lưu khoá" /></span>
            </Button>
          </div>
        )}
        {needsSecret && secretSaved && (
          <p className="text-[10px] text-status-ok-text" data-testid="api-config-secret-saved">
            <FormattedMessage id="api_config.secretSaved" defaultMessage="Đã lưu bí mật vào két mã hoá (không hiển thị lại)." />
          </p>
        )}
      </div>

      <p className="flex items-start gap-1.5 text-[10px] text-muted-foreground">
        <Info className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
        <FormattedMessage id="api_config.loginHint" defaultMessage="Nếu nguồn của bạn là một cổng web phải ĐĂNG NHẬP bằng form (không có API key), hãy dùng nguồn “Ghi & phát lại trình duyệt” thay vì API." />
      </p>

      {error && <p className="text-[11px] text-status-err-text" role="alert" data-testid="api-config-error">{error}</p>}

      <Button type="button" size="sm" className="h-8 text-xs" data-testid="api-config-save"
        disabled={saving} onClick={() => void saveConfig()}>
        {saving ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Save className="mr-1 h-3.5 w-3.5" aria-hidden="true" />}
        <FormattedMessage id="api_config.save" defaultMessage="Lưu cấu hình API" />
      </Button>
    </div>
  );
}
