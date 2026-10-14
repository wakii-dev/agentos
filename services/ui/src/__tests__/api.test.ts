// @vitest-environment jsdom
//
// Keystone coverage for the HTTP client `src/lib/api.ts` (~165 methods + the
// `call()` core, the auth/tenant helpers, the URL builders, the team-analysis
// normaliser, and the SSE chat stream). Each `api.*` method is exercised through
// a stubbed global `fetch` so we assert (a) the exact path/method/body the method
// sends and (b) that it returns the unwrapped data the callers rely on. The
// 401-redirect + logout paths are owned by auth-expiry.test.ts; here we cover the
// happy paths, the blob branch, the FormData branch, the 403 NO_TENANT branch,
// and the data-unwrap helpers that wrap the envelope responses.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// teamChatStream uses @microsoft/fetch-event-source — capture the config so we
// can deterministically drive its callbacks instead of opening a real stream.
const fesCalls: Array<{ url: string; init: Record<string, unknown> }> = [];
vi.mock('@microsoft/fetch-event-source', () => ({
  fetchEventSource: vi.fn((url: string, init: Record<string, unknown>) => {
    fesCalls.push({ url, init });
    return Promise.resolve();
  }),
}));

import { api, TeamStatus, TeamInputType, extractGraphInvalid } from '@/lib/api';
import { ApiError } from '@/lib/api-errors';

const BASE = '/api';
const TOKEN_KEY = 'agentops.token';

// A signature-less JWT carrying a `chain` claim (login's loop-guard requires it).
function fakeJwt(chain = 'fptshop'): string {
  const b64url = (o: unknown) =>
    btoa(JSON.stringify(o)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${b64url({ alg: 'none' })}.${b64url({ chain })}.sig`;
}

import { stubJson, lastCall, lastPath, lastMethod, lastBody } from './helpers/apiFetchStub';

beforeEach(() => {
  localStorage.clear();
  fesCalls.length = 0;
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// ── module-level constants ──────────────────────────────────────────────────
describe('api: exported enums + re-exports', () => {
  it('TeamStatus / TeamInputType carry the canonical literals', () => {
    expect(TeamStatus.Draft).toBe('draft');
    expect(TeamStatus.Activated).toBe('activated');
    expect(TeamStatus.Deactivated).toBe('deactivated');
    expect(TeamInputType.Text).toBe('text');
    expect(TeamInputType.Upload).toBe('upload');
    expect(TeamInputType.Both).toBe('both');
  });
  it('re-exports extractGraphInvalid from api-errors', () => {
    expect(extractGraphInvalid({ error: 'GRAPH_INVALID', validation_errors: ['x'] }))
      .toEqual({ error: 'GRAPH_INVALID', validation_errors: ['x'] });
    expect(extractGraphInvalid({ error: 'OTHER' })).toBeNull();
  });
});

// ── auth helpers ──────────────────────────────────────────────────────────────
describe('api: auth + identity helpers', () => {
  it('login stores token+user when the JWT carries a chain claim', async () => {
    const jwt = fakeJwt('fptshop');
    stubJson({ access_token: jwt, user: { id: 'u1', username: 'alice' } });
    const r = await api.login('alice', 'pw');
    expect(lastPath()).toBe('/auth/login');
    expect(lastMethod()).toBe('POST');
    expect(lastBody()).toEqual({ username: 'alice', password: 'pw' });
    expect(r.access_token).toBe(jwt);
    expect(localStorage.getItem(TOKEN_KEY)).toBe(jwt);
    expect(JSON.parse(localStorage.getItem('agentops.user')!)).toEqual({ id: 'u1', username: 'alice' });
    expect(api.isAuthed()).toBe(true);
    expect(api.user()).toEqual({ id: 'u1', username: 'alice' });
  });

  it('login throws NO_TENANT (403) when the token has no chain claim and does NOT store it', async () => {
    const noChain = (() => {
      const b64url = (o: unknown) => btoa(JSON.stringify(o)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
      return `${b64url({ alg: 'none' })}.${b64url({ sub: 'u1' })}.sig`;
    })();
    stubJson({ access_token: noChain, user: { id: 'u1', username: 'bob' } });
    await expect(api.login('bob', 'pw')).rejects.toBeInstanceOf(ApiError);
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
  });

  it('isAuthed reflects token presence; user() returns null when unset', () => {
    expect(api.isAuthed()).toBe(false);
    expect(api.user()).toBeNull();
    localStorage.setItem(TOKEN_KEY, 'tkn');
    expect(api.isAuthed()).toBe(true);
  });

  it('logout clears token, user, and the tenant pin/selection keys', () => {
    localStorage.setItem(TOKEN_KEY, 'tkn');
    localStorage.setItem('agentops.user', '{}');
    localStorage.setItem('aops.tenant', 'long_chau');
    localStorage.setItem('aops.tenant.pinned', '1');
    api.logout();
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(localStorage.getItem('agentops.user')).toBeNull();
    expect(localStorage.getItem('aops.tenant')).toBeNull();
    expect(localStorage.getItem('aops.tenant.pinned')).toBeNull();
  });

  it('getIdentity / notification channels round-trip', async () => {
    stubJson({ provider: 'keycloak', account_url: 'x' });
    expect(await api.getIdentity()).toEqual({ provider: 'keycloak', account_url: 'x' });
    expect(lastPath()).toBe('/me/identity');

    stubJson({ channels: { email: true } });
    await api.getNotificationChannels();
    expect(lastPath()).toBe('/me/notifications/channels');
    expect(lastMethod()).toBe('GET');

    stubJson({ ok: true });
    await api.updateNotificationChannels({ email: true } as never);
    expect(lastPath()).toBe('/me/notifications/channels');
    expect(lastMethod()).toBe('PUT');
    expect(lastBody()).toEqual({ email: true });
  });
});

// ── call() core behaviours (headers, body shaping, content-type branches) ──────
describe('api: call() core', () => {
  it('attaches Bearer token + Accept-Language from localStorage', async () => {
    localStorage.setItem(TOKEN_KEY, 'tkn-123');
    localStorage.setItem('aops.locale', 'en');
    stubJson([]);
    await api.getAgents();
    const h = lastCall().init.headers as Record<string, string>;
    expect(h.Authorization).toBe('Bearer tkn-123');
    expect(h['Accept-Language']).toBe('en');
  });

  it('defaults Accept-Language to vi when none stored, no Authorization without token', async () => {
    stubJson([]);
    await api.getAgents();
    const h = lastCall().init.headers as Record<string, string>;
    expect(h['Accept-Language']).toBe('vi');
    expect(h.Authorization).toBeUndefined();
  });

  it('JSON-encodes object bodies + sets Content-Type', async () => {
    stubJson({ id: 'a1' });
    await api.createAgent({ display_name: 'X' });
    const h = lastCall().init.headers as Record<string, string>;
    expect(h['Content-Type']).toBe('application/json');
    expect(lastBody()).toEqual({ display_name: 'X' });
  });

  it('sends FormData bodies WITHOUT a JSON Content-Type (browser sets the boundary)', async () => {
    stubJson({ id: 'f1', filename: 'a.csv', path: '/p' });
    const file = new File(['col\n1'], 'a.csv', { type: 'text/csv' });
    await api.upload(file);
    expect(lastPath()).toBe('/uploads');
    expect(lastMethod()).toBe('POST');
    const h = lastCall().init.headers as Record<string, string>;
    expect(h['Content-Type']).toBeUndefined();
    expect(lastCall().init.body).toBeInstanceOf(FormData);
  });

  it('returns a Blob when the response is not application/json', async () => {
    stubJson('binary-bytes', 200, 'application/octet-stream');
    const res = await api.getAuditExport('run-1');
    // Realm-safe Blob check: the Blob returned by the fetch stub can be from a different
    // realm than the test's global Blob (CI jsdom/node), so `instanceof Blob` is flaky;
    // assert the [[Class]] tag instead.
    expect(Object.prototype.toString.call(res)).toBe('[object Blob]');
    expect(lastPath()).toBe('/runs/run-1/audit');
  });

  it('throws ApiError on a non-401/403 failure carrying status + body', async () => {
    stubJson({ detail: 'boom' }, 500);
    await expect(api.getAgents()).rejects.toBeInstanceOf(ApiError);
    try {
      stubJson({ detail: 'boom' }, 500);
      await api.getAgents();
    } catch (e) {
      expect((e as ApiError).status).toBe(500);
      expect((e as ApiError).body).toEqual({ detail: 'boom' });
    }
  });

  it('on 403 NO_TENANT throws ApiError(403) + bounces to /login?reason=tenant', async () => {
    // redirectToLogin() calls window.location.assign — install a spy so the real
    // jsdom navigation (unimplemented) is not triggered, and assert the bounce.
    const orig = window.location;
    const assign = vi.fn();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { pathname: '/agents', search: '', assign },
    });
    try {
      stubJson('forbidden: NO_TENANT for caller', 403, 'text/plain');
      await expect(api.getAgents()).rejects.toMatchObject({ status: 403 });
      expect(assign).toHaveBeenCalledTimes(1);
      expect(assign.mock.calls[0][0] as string).toContain('reason=tenant');
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: orig });
    }
  });

  it('a plain 403 (role denial, no NO_TENANT marker) still throws ApiError(403)', async () => {
    stubJson({ detail: { error: 'FORBIDDEN' } }, 403);
    await expect(api.getAgents()).rejects.toMatchObject({ status: 403 });
  });
});

// ── workflows / runs / approvals / artifacts (path + method + return) ──────────
describe('api: workflows + runs + approvals', () => {
  it('workflows() builds the paginated query string', async () => {
    stubJson({ items: [], page: 2, page_size: 50, total: 0 });
    const r = await api.workflows({ page: 2, page_size: 50 });
    expect(lastPath()).toBe('/workflows?page=2&page_size=50');
    expect(r.page).toBe(2);
  });
  it('workflow(id) + clone + publish + versions + crud', async () => {
    stubJson({ id: 'wf1' }); await api.workflow('wf1'); expect(lastPath()).toBe('/workflows/wf1');
    stubJson({ id: 'wf2', name: 'C' }); await api.cloneWorkflow('wf1', 'C');
    expect(lastPath()).toBe('/workflows/wf1/clone'); expect(lastBody()).toEqual({ name: 'C' });
    stubJson({ id: 'wf1' }); await api.publishWorkflow('wf1'); expect(lastPath()).toBe('/workflows/wf1/publish');
    stubJson([]); await api.getWorkflowVersions('wf1'); expect(lastPath()).toBe('/workflows/wf1/versions');
    stubJson({ id: 'n', name: 'N', status: 'draft' });
    await api.createWorkflow({ name: 'N' }); expect(lastMethod()).toBe('POST');
    stubJson({ id: 'wf1' }); await api.updateWorkflow('wf1', { name: 'R' }); expect(lastMethod()).toBe('PUT');
    stubJson({}); await api.deleteWorkflow('wf1'); expect(lastMethod()).toBe('DELETE');
  });
  it('runs: startRun, listRuns, getRun, cancelRun', async () => {
    stubJson({ run_id: 'r1' });
    await api.startRun('wf1', { a: 1 });
    expect(lastPath()).toBe('/runs'); expect(lastBody()).toEqual({ workflow_id: 'wf1', inputs: { a: 1 } });
    stubJson({ items: [], page: 1, page_size: 20, total: 0 });
    await api.listRuns({ page: 1 }); expect(lastPath()).toBe('/runs?page=1');
    stubJson({ id: 'r1' }); await api.getRun('r1'); expect(lastPath()).toBe('/runs/r1');
    stubJson({ status: 'cancelled', run_id: 'r1' });
    await api.cancelRun('r1'); expect(lastPath()).toBe('/runs/r1/cancel'); expect(lastMethod()).toBe('POST');
  });
  it('approvals: list (with + without status) and decide (string + payload)', async () => {
    stubJson([]); await api.listApprovals(); expect(lastPath()).toBe('/approvals');
    stubJson([]); await api.listApprovals('pending'); expect(lastPath()).toBe('/approvals?status=pending');
    stubJson({ status: 'approved' });
    await api.decide('a1', 'approved', 'looks good');
    expect(lastPath()).toBe('/approvals/a1/decide');
    expect(lastBody()).toEqual({ status: 'approved', comment: 'looks good' });
    stubJson({ status: 'rejected' });
    await api.decide('a1', 'rejected', { reason_category: 'risk', reason_note: 'too high' });
    expect(lastBody()).toEqual({ status: 'rejected', comment: '[risk] too high', reason_category: 'risk', reason_note: 'too high' });
  });
  it('uploads preview + run inspection endpoints', async () => {
    stubJson({}); await api.previewUploads({ files: [] }); expect(lastPath()).toBe('/uploads/preview');
    stubJson([]); await api.getSourceFiles('r1'); expect(lastPath()).toBe('/runs/r1/source-files');
    stubJson({}); await api.getAgentWork('r1'); expect(lastPath()).toBe('/runs/r1/agent-work');
    stubJson({}); await api.rerunAgent('r1', 'ag1', 'flaky');
    expect(lastPath()).toBe('/runs/r1/agents/ag1/rerun'); expect(lastBody()).toEqual({ reason: 'flaky' });
    stubJson({}); await api.rerunAgent('r1', 'ag1');
    expect(lastBody()).toEqual({ reason: '' });
    stubJson([]); await api.getContributions('r1'); expect(lastPath()).toBe('/runs/r1/contributions');
    stubJson({ items: [], page: 1, page_size: 20, total: 0 });
    await api.listAudit({ runId: 'r1', page: 1 });
    expect(lastPath()).toBe('/audit?page=1&run_id=r1');
  });
});

// ── URL builder helpers (synchronous, token-aware) ─────────────────────────────
describe('api: URL builders', () => {
  it('downloadUrl / sourceFileUrl / testRunFileUrl embed the encoded token', () => {
    localStorage.setItem(TOKEN_KEY, 'a b/c');
    expect(api.downloadUrl(42)).toBe(`${BASE}/artifacts/42/download?t=a%20b%2Fc`);
    expect(api.sourceFileUrl('r1', 'my file.xlsx'))
      .toBe(`${BASE}/runs/r1/source-files/my%20file.xlsx?t=a%20b%2Fc`);
    expect(api.testRunFileUrl('/v1/x?key=k'))
      .toBe(`${BASE}/v1/x?key=k&t=a%20b%2Fc`);
  });
  it('encodes an empty token when none is set', () => {
    expect(api.downloadUrl('art')).toBe(`${BASE}/artifacts/art/download?t=`);
  });
});

// ── artifactDownloadInfo (presigned JSON; noAuthRedirect) ──────────────────────
describe('api: artifactDownloadInfo', () => {
  it('GETs /artifacts/{id}/download-url and returns {url, filename}', async () => {
    stubJson({ url: 'https://s3-sgn10.example.com/signed?sig=1', filename: 'report.xlsx' });
    const r = await api.artifactDownloadInfo(66);
    expect(lastPath()).toBe('/artifacts/66/download-url');
    expect(lastMethod()).toBe('GET');
    expect(r).toEqual({ url: 'https://s3-sgn10.example.com/signed?sig=1', filename: 'report.xlsx' });
  });

  it('on 401 throws ApiError WITHOUT bouncing to /login (noAuthRedirect)', async () => {
    // redirectToLogin() would call window.location.assign — install a spy and
    // assert it is NEVER called (the artifact download surfaces its own inline 401).
    const orig = window.location;
    const assign = vi.fn();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { pathname: '/runs/r1', search: '', assign },
    });
    try {
      stubJson('unauthorized', 401, 'text/plain');
      let caught: unknown;
      try {
        await api.artifactDownloadInfo(66);
      } catch (e) {
        caught = e;
      }
      expect(caught).toBeInstanceOf(ApiError);
      expect((caught as ApiError).status).toBe(401);
      expect(assign).not.toHaveBeenCalled();
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: orig });
    }
  });
});

// ── admin: tenants / domains / flags / nist / redaction / rbac / users ─────────
describe('api: admin endpoints (envelope unwrap)', () => {
  it('listTenants/adminListTenants unwrap the {tenants} envelope and default to []', async () => {
    stubJson({ tenants: [{ slug: 't1' }], count: 1 });
    expect(await api.listTenants()).toEqual([{ slug: 't1' }]);
    expect(lastPath()).toBe('/tenants');
    stubJson({ count: 0 });
    expect(await api.adminListTenants()).toEqual([]);
    expect(lastPath()).toBe('/admin/tenants');
  });
  it('tenant create/update', async () => {
    stubJson({ slug: 't1' }); await api.adminCreateTenant({ slug: 't1' } as never);
    expect(lastMethod()).toBe('POST');
    stubJson({ slug: 't1' }); await api.adminUpdateTenant('t 1', { display_name: 'D' } as never);
    expect(lastPath()).toBe('/admin/tenants/t%201'); expect(lastMethod()).toBe('PUT');
  });
  it('tenant flags list + set', async () => {
    stubJson({ tenant_id: 't1', flags: [{ flag_key: 'x', enabled: true }] });
    expect(await api.listTenantFlags('t1')).toEqual([{ flag_key: 'x', enabled: true }]);
    expect(lastPath()).toBe('/admin/tenant-flags?tenant_id=t1');
    stubJson({ flag_key: 'x', enabled: false });
    await api.setTenantFlag('t1', 'x', false);
    expect(lastBody()).toEqual({ tenant_id: 't1', flag_key: 'x', enabled: false });
  });
  it('domains list/create/update + nist + redaction', async () => {
    stubJson({ domains: [{ slug: 'd' }], count: 1 });
    expect(await api.listDomains()).toEqual([{ slug: 'd' }]);
    stubJson({ domains: [], count: 0 }); expect(await api.adminListDomains()).toEqual([]);
    stubJson({ slug: 'd' }); await api.adminCreateDomain({ slug: 'd' } as never); expect(lastMethod()).toBe('POST');
    stubJson({ slug: 'd' }); await api.adminUpdateDomain('d', {} as never); expect(lastMethod()).toBe('PUT');

    stubJson({ vertical: 'fin', profile: { foo: 1 }, history: [] });
    expect(await api.adminGetNistProfile('d')).toEqual({ foo: 1, vertical: 'fin' });
    stubJson({ vertical: 'fin', profile: { foo: 2, vertical: 'override' } });
    expect(await api.adminUpdateNistProfile('d', {} as never)).toEqual({ foo: 2, vertical: 'override' });

    stubJson({ domain: 'd', policies: [{ id: 1 }], count: 1 });
    expect(await api.adminGetRedaction('d')).toEqual([{ id: 1 }]);
    stubJson({ domain: 'd', policy: { id: 9 } });
    expect(await api.adminUpdateRedaction('d', {} as never)).toEqual({ id: 9 });
  });
  it('tenant-domains list + set', async () => {
    stubJson({ tenant_id: 't', bindings: [{ domain_id: 'd', enabled: true }], count: 1 });
    expect(await api.adminListTenantDomains('t')).toEqual([{ domain_id: 'd', enabled: true }]);
    expect(lastPath()).toBe('/admin/tenant-domains?tenant_id=t');
    stubJson({ domain_id: 'd', enabled: false });
    await api.adminSetTenantDomain('t', 'd', false);
    expect(lastBody()).toEqual({ tenant_id: 't', domain_id: 'd', enabled: false });
  });
  it('rbac permissions + roles + set', async () => {
    stubJson({ permissions: [{ key: 'p' }], count: 1 });
    expect(await api.adminListRbacPermissions()).toEqual([{ key: 'p' }]);
    stubJson({ roles: ['admin'], count: 1 });
    expect(await api.adminListRoles()).toEqual(['admin']);
    stubJson({ key: 'p', roles: ['admin'] });
    await api.adminSetRbacPermission('p key', ['admin']);
    expect(lastPath()).toBe('/admin/rbac-permissions/p%20key');
    expect(lastBody()).toEqual({ roles: ['admin'] });
  });
  it('admin users: list (search), create, set roles, set enabled, policies', async () => {
    stubJson([]); await api.adminListUsers(); expect(lastPath()).toBe('/admin/users');
    stubJson([]); await api.adminListUsers('al ice'); expect(lastPath()).toBe('/admin/users?search=al%20ice');
    stubJson({ id: 'u1' }); await api.adminCreateUser({ username: 'u' } as never); expect(lastMethod()).toBe('POST');
    stubJson({ ok: true }); await api.adminSetUserRoles('u 1', ['admin']);
    expect(lastPath()).toBe('/admin/users/u%201/roles'); expect(lastBody()).toEqual({ roles: ['admin'] });
    stubJson({ ok: true }); await api.adminSetUserEnabled('u1', false);
    expect(lastBody()).toEqual({ enabled: false });
    stubJson([]); await api.adminListPolicies(); expect(lastPath()).toBe('/admin/policies');
    stubJson({}); await api.adminSavePolicy({ id: 'p' } as never); expect(lastMethod()).toBe('POST');
  });
  it('departments list/create/update + builder kinds + archetypes + org-chart', async () => {
    stubJson({ departments: [{ slug: 'd' }], count: 1 });
    expect(await api.listDepartments()).toEqual([{ slug: 'd' }]);
    stubJson({ departments: [], count: 0 }); expect(await api.adminListDepartments()).toEqual([]);
    stubJson({ slug: 'd' }); await api.adminCreateDepartment({ slug: 'd' }); expect(lastMethod()).toBe('POST');
    stubJson({ slug: 'd' }); await api.adminUpdateDepartment('d', {}); expect(lastMethod()).toBe('PUT');
    stubJson({ op_kinds: [], ac_kinds: [], step_types: [] });
    await api.getBuilderKinds(); expect(lastPath()).toBe('/builder/kinds');
    stubJson([]); await api.getArchetypes(); expect(lastPath()).toBe('/archetypes');
    stubJson([]); await api.getOrgChart(); expect(lastPath()).toBe('/org-chart');
    stubJson({}); await api.getAgentTypeConfigSchema('a b'); expect(lastPath()).toBe('/archetypes/a%20b/config-schema');
  });
});

// ── tools / capabilities / agent-type proposals ───────────────────────────────
describe('api: tools, capabilities, proposals', () => {
  it('listTools unwraps {tools}; listCapabilities passes through', async () => {
    stubJson({ tools: [{ name: 't' }], count: 1 });
    expect(await api.listTools()).toEqual([{ name: 't' }]);
    stubJson({ count: 0 }); expect(await api.listTools()).toEqual([]);
    stubJson([{ name: 'c' }]); expect(await api.listCapabilities()).toEqual([{ name: 'c' }]);
  });
  it('agent-type proposals: list, propose, approve, reject, get, edit, withdraw', async () => {
    stubJson([]); await api.listAgentTypeProposals(); expect(lastPath()).toBe('/agent-type-proposals');
    stubJson([]); await api.listAgentTypeProposals('pending');
    expect(lastPath()).toBe('/agent-type-proposals?status=pending');
    stubJson({}); await api.proposeAgentType({ proposed_id: 'p', reason: 'r', suggested_config_schema: {} });
    expect(lastMethod()).toBe('POST');
    stubJson({}); await api.approveAgentTypeProposal('p1'); expect(lastPath()).toBe('/agent-type-proposals/p1/approve');
    stubJson({}); await api.rejectAgentTypeProposal('p1', 'no');
    expect(lastPath()).toBe('/agent-type-proposals/p1/reject'); expect(lastBody()).toEqual({ reason: 'no' });
    stubJson({}); await api.getAgentTypeProposal('p1'); expect(lastPath()).toBe('/agent-type-proposals/p1');
    stubJson({}); await api.editAgentTypeProposal('p1', { reason: 'x' });
    expect(lastMethod()).toBe('PATCH');
    stubJson({}); await api.withdrawAgentTypeProposal('p1'); expect(lastPath()).toBe('/agent-type-proposals/p1/withdraw');
  });
});

// ── agents crud + drafts + schedules ───────────────────────────────────────────
describe('api: agents + drafts + schedules', () => {
  it('agents: list, get, create, update, config, delete', async () => {
    stubJson([]); await api.getAgents(); expect(lastPath()).toBe('/agents');
    stubJson({}); await api.getAgent('a1'); expect(lastPath()).toBe('/agents/a1');
    stubJson({ agent_id: 'a1', display_name: 'X', status: 'active' });
    await api.createAgent({ display_name: 'X' }); expect(lastMethod()).toBe('POST');
    stubJson({}); await api.updateAgent('a1', { display_name: 'Y' }); expect(lastMethod()).toBe('PUT');
    stubJson({}); await api.updateAgentConfig('a1', { k: 1 });
    expect(lastPath()).toBe('/agents/a1/config'); expect(lastBody()).toEqual({ config: { k: 1 } });
    stubJson({}); await api.deleteAgent('a1'); expect(lastMethod()).toBe('DELETE');
  });
  it('drafts: list, get, create, update, publish, validate, dry-run', async () => {
    stubJson([]); await api.listDrafts('t1'); expect(lastPath()).toBe('/templates/t1/drafts');
    stubJson({}); await api.getDraft('t1', 'd1'); expect(lastPath()).toBe('/templates/t1/drafts/d1');
    stubJson({}); await api.createDraft('t1', { nodes: [], edges: [] }); expect(lastMethod()).toBe('POST');
    stubJson({}); await api.updateDraft('t1', 'd1', { nodes: [], edges: [] }); expect(lastMethod()).toBe('PUT');
    stubJson({}); await api.publishDraft('t1', 'd1'); expect(lastPath()).toBe('/templates/t1/drafts/d1/publish');
    stubJson({ valid: true, errors: [] }); await api.validateWorkflow('t1', { nodes: [], edges: [] });
    expect(lastPath()).toBe('/templates/t1/validate');
    stubJson({}); await api.dryRunWorkflow('t1', { nodes: [], edges: [] });
    expect(lastPath()).toBe('/templates/t1/dry-run');
  });
  it('schedules: get, create, update, delete', async () => {
    stubJson({ schedule: null }); await api.getSchedule('wf1'); expect(lastPath()).toBe('/workflows/wf1/schedule');
    stubJson({}); await api.createSchedule('wf1', { cron_expression: '* * * * *' }); expect(lastMethod()).toBe('POST');
    stubJson({}); await api.updateSchedule('wf1', { cron_expression: '0 * * * *' }); expect(lastMethod()).toBe('PUT');
    stubJson({}); await api.deleteSchedule('wf1'); expect(lastMethod()).toBe('DELETE');
  });
});

// ── AI copilot endpoints ────────────────────────────────────────────────────────
describe('api: AI copilot endpoints', () => {
  it('all AI endpoints post to /ai/* with the body forwarded', async () => {
    const cases: Array<[() => Promise<unknown>, string]> = [
      [() => api.aiSuggestConfig({ step_type: 's', sample_metadata: {} }), '/ai/suggest-config'],
      [() => api.aiChat({ message: 'hi' }), '/ai/chat'],
      [() => api.aiDraftWorkflow({ description: 'd' }), '/ai/draft-workflow'],
      [() => api.aiExplainValidation({ nodes: [], edges: [] }), '/ai/explain-validation'],
      [() => api.aiDraftWorkflowV3({ message: 'm' }), '/ai/draft-workflow-v3'],
      [() => api.aiExplainStep({ step: {} }), '/ai/explain-step'],
      [() => api.aiValidateDSLPreSave({ dsl: {} }), '/ai/validate-dsl-pre-save'],
      [() => api.aiTestRunSynthetic({ dsl: {} }), '/ai/test-run-synthetic'],
      [() => api.aiSuggestSchedule({ workflow: {} }), '/ai/suggest-schedule'],
    ];
    for (const [fn, path] of cases) {
      stubJson({});
      await fn();
      expect(lastPath()).toBe(path);
      expect(lastMethod()).toBe('POST');
    }
  });
});


// ── diagnostic / recordings / tasks / sessions ────────────────────────────────
describe('api: diagnostic, recordings, tasks, sessions', () => {
  it('diagnostic questions + score', async () => {
    stubJson({ axes: [], questions: [] }); await api.diagnosticQuestions();
    expect(lastPath()).toBe('/diagnostic/questions');
    stubJson({ organization_name: 'O', overall_score: 3, overall_level: 3, axis_scores: [], recommendations: [] });
    await api.diagnosticScore({ answers: [], organization_name: 'O' });
    expect(lastMethod()).toBe('POST');
  });
  it('recordings lifecycle', async () => {
    stubJson({ recording_id: 'rec1', session_id: 's', ws_url: 'ws' });
    await api.recordingStart('a1', { target_url: 'u' });
    expect(lastPath()).toBe('/v1/agents/a1/recordings/start');
    stubJson([]); await api.portalCatalog(); expect(lastPath()).toBe('/portal-catalog');
    stubJson({}); await api.recordingStop('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/stop');
    stubJson({}); await api.recordingDiscard('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/discard');
    stubJson([]); await api.recordingList('a1'); expect(lastPath()).toBe('/v1/agents/a1/recordings');
    stubJson({}); await api.recordingGet('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1');
    stubJson({ status: 'running' }); await api.recordingTestRun('a1', 'rec1', { dynamic_params: {} });
    expect(lastMethod()).toBe('POST');
    stubJson({ status: 'running', downloads: [], error: null, failed_step_seq: null });
    await api.recordingTestRunStatus('a1', 'rec1');
    expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/test-run/status');
    stubJson({ status: 'ok', downloads: [], error: null, failed_step_seq: null });
    await api.recordingTestRunStatus('a1', 'rec1', 'inv1');
    expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/test-run/status?invocation_id=inv1');
    stubJson({}); await api.recordingUpdate('a1', 'rec1', { recorded_steps: [] }); expect(lastMethod()).toBe('PUT');
    stubJson({}); await api.recordingDetect('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/detect');
    stubJson({}); await api.recordingRerecord('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/rerecord');
    stubJson([]); await api.recordingVersions('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/versions');
    stubJson({}); await api.recordingRollback('a1', 'rec1'); expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/rollback');
    stubJson({}); await api.recordingDiff('a1', 'rec1', 'rec0');
    expect(lastPath()).toBe('/v1/agents/a1/recordings/rec1/diff?compare_to=rec0');
  });
  it('tasks + sessions', async () => {
    stubJson([]); await api.tasksPending(); expect(lastPath()).toBe('/v1/tasks/pending');
    stubJson({}); await api.taskGet('t1'); expect(lastPath()).toBe('/v1/tasks/t1');
    stubJson({ ok: true, task_id: 't1' }); await api.taskComplete('t1', { v: 1 });
    expect(lastBody()).toEqual({ response_data: { v: 1 } });
    stubJson([]); await api.listSessions(); expect(lastPath()).toBe('/sessions');
    stubJson({}); await api.getSession('s1'); expect(lastPath()).toBe('/sessions/s1');
    stubJson({}); await api.startSession('sys', 'url', 'ent');
    expect(lastBody()).toEqual({ source_system: 'sys', target_url: 'url', entity: 'ent' });
    stubJson({}); await api.captureSession('s1', { c: 1 }); expect(lastBody()).toEqual({ cookies: { c: 1 } });
    stubJson({}); await api.revokeSession('s1'); expect(lastPath()).toBe('/sessions/s1/revoke');
    stubJson({}); await api.transferSessionOwner('s1', 'bob');
    expect(lastBody()).toEqual({ new_owner: 'bob' });
  });
});

// ── value / ROI metrics + diagnosis goals ──────────────────────────────────────
describe('api: value metrics + diagnosis goals', () => {
  it('value summary/trend/breakdown/definitions/assumptions', async () => {
    stubJson({}); await api.valueSummary({ from: '2026-01-01' });
    expect(lastPath()).toBe('/metrics/value/summary?from=2026-01-01');
    stubJson({}); await api.valueTrend({ bucket: 'day' });
    expect(lastPath()).toBe('/metrics/value/trend?bucket=day');
    stubJson({}); await api.valueBreakdown({ group_by: 'workflow' });
    expect(lastPath()).toBe('/metrics/value/breakdown?group_by=workflow');
    stubJson({}); await api.valueDefinitions(); expect(lastPath()).toBe('/metrics/value/definitions');
    stubJson({ tenant_id: 't', updated: {} });
    await api.updateValueAssumptions({ assumptions: {} } as never);
    expect(lastMethod()).toBe('PUT');
  });
  it('diagnosis bottlenecks/evidence/refresh + goals crud', async () => {
    stubJson({}); await api.diagnosisBottlenecks({ domain: 'fin', limit: 5 });
    expect(lastPath()).toBe('/diagnosis/bottlenecks?domain=fin&limit=5');
    stubJson({}); await api.diagnosisEvidence('ref 1', { domain: 'fin' });
    expect(lastPath()).toBe('/diagnosis/bottlenecks/ref%201/evidence?domain=fin');
    stubJson({}); await api.diagnosisRefresh({ window_days: 30 });
    expect(lastMethod()).toBe('POST');
    stubJson({}); await api.listGoals({ domain: 'fin' }); expect(lastPath()).toBe('/goals?domain=fin');
    stubJson({}); await api.goalMetrics(); expect(lastPath()).toBe('/goals/metrics');
    stubJson({}); await api.goalSeries('g 1'); expect(lastPath()).toBe('/goals/g%201/series');
    stubJson({}); await api.createGoal({ metric: 'm' } as never); expect(lastMethod()).toBe('POST');
    stubJson({}); await api.updateGoal('g1', { metric: 'm' } as never); expect(lastMethod()).toBe('PATCH');
    stubJson({}); await api.createGoalFromBottleneck({ metric: 'm' } as never);
    expect(lastPath()).toBe('/goals/from-bottleneck');
  });
});

// ── teamChatStream (SSE) ────────────────────────────────────────────────────────
describe('api: teamChatStream (SSE)', () => {
  it('opens an SSE POST with auth + body and returns an abort fn', () => {
    localStorage.setItem(TOKEN_KEY, 'tkn');
    const abort = api.teamChatStream('s 1', 'hello', {});
    expect(typeof abort).toBe('function');
    expect(fesCalls).toHaveLength(1);
    const { url, init } = fesCalls[0];
    expect(url).toBe(`${BASE}/v1/teams/s%201/chat`);
    expect(init.method).toBe('POST');
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer tkn');
    expect(JSON.parse(init.body as string)).toEqual({ message: 'hello' });
    abort(); // exercise the returned cleanup (abort + settled flag)
  });

  it('routes each SSE event type to the right handler and aborts on terminals', async () => {
    const onDelta = vi.fn(), onToolCall = vi.fn(), onDraftUpdated = vi.fn(), onDone = vi.fn();
    api.teamChatStream('s1', 'hi', { onDelta, onToolCall, onDraftUpdated, onDone });
    const init = fesCalls[0].init as { onmessage: (e: { event: string; data: string }) => void };
    init.onmessage({ event: 'delta', data: JSON.stringify({ text: 'tok' }) });
    expect(onDelta).toHaveBeenCalledWith('tok');
    init.onmessage({ event: 'tool_call', data: JSON.stringify({ name: 'merge', summary_vi: 'gộp' }) });
    expect(onToolCall).toHaveBeenCalledWith('merge', 'gộp');
    init.onmessage({ event: 'draft_updated', data: JSON.stringify({ fields: ['a'], version: 3 }) });
    expect(onDraftUpdated).toHaveBeenCalledWith(['a'], 3);
    init.onmessage({ event: 'done', data: JSON.stringify({ reply: 'r', analysis_changed: true, suggested_replies: [], clarifying_questions: [], mock: false, turn_id: 't1' }) });
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ reply: 'r', analysis_changed: true, turn_id: 't1' }));
  });

  it('ask_user is a terminal interview frame', () => {
    const onAskUser = vi.fn();
    api.teamChatStream('s1', 'hi', { onAskUser });
    const init = fesCalls[0].init as { onmessage: (e: { event: string; data: string }) => void };
    init.onmessage({ event: 'ask_user', data: JSON.stringify({ question: 'Q?', options: ['a', 'b'], turn_id: 't9' }) });
    expect(onAskUser).toHaveBeenCalledWith({ question: 'Q?', options: ['a', 'b'], turn_id: 't9' });
  });

  it('error event + a torn (unparseable) frame are tolerated', () => {
    const onError = vi.fn(), onDelta = vi.fn();
    api.teamChatStream('s1', 'hi', { onError, onDelta });
    const init = fesCalls[0].init as { onmessage: (e: { event: string; data: string }) => void };
    init.onmessage({ event: 'delta', data: '{bad json' }); // tolerated → emits '' text
    expect(onDelta).toHaveBeenCalledWith('');
    init.onmessage({ event: 'error', data: JSON.stringify({ message_vi: 'lỗi rồi' }) });
    expect(onError).toHaveBeenCalledWith('lỗi rồi');
  });

  it('onopen rejects a non-event-stream response with the body detail', async () => {
    api.teamChatStream('s1', 'hi', {});
    const init = fesCalls[0].init as { onopen: (r: Response) => Promise<void> };
    const bad = new Response(JSON.stringify({ detail: 'rate limited' }), {
      status: 429, headers: { 'content-type': 'application/json' },
    });
    await expect(init.onopen(bad)).rejects.toThrow('rate limited');
  });

  it('onopen resolves for a real text/event-stream response', async () => {
    api.teamChatStream('s1', 'hi', {});
    const init = fesCalls[0].init as { onopen: (r: Response) => Promise<void> };
    const good = new Response('', { status: 200, headers: { 'content-type': 'text/event-stream' } });
    await expect(init.onopen(good)).resolves.toBeUndefined();
  });

  it('onerror surfaces via onError and rethrows to stop the (non-)retry', () => {
    const onError = vi.fn();
    api.teamChatStream('s1', 'hi', { onError });
    const init = fesCalls[0].init as { onerror: (e: unknown) => unknown };
    expect(() => init.onerror(new Error('conn dropped'))).toThrow('conn dropped');
    expect(onError).toHaveBeenCalledWith('conn dropped');
  });
});
