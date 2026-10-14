// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call } from './_client';
import type { Session } from '@/types/api';
import { parseProbeOutcome, parseRemediationApplyResult, parseSessionRemediation, parseSessionRevokeResult, type ProbeOutcome, type RemediationApplyResult, type SessionRemediation, type SessionRevokeResult } from '@/lib/sessionContracts';

export const sessionsApi = {

  // Sessions
  listSessions: () => call<Session[]>("/sessions"),
  getSession: (id: string) => call<Session>(`/sessions/${id}`),
  startSession: (source_system: string, target_url?: string, entity?: string | null, name?: string) =>
    call<{ session_id: string; name: string; entity?: string; target_url: string; browser_ws_url: string; key?: string }>("/sessions/start", { method: "POST", body: { source_system, target_url, entity, name: name || undefined } }),
  // TD-0148: mint a SHORT-LIVED, resource-scoped ticket for the live-capture browser WS.
  // The bearer travels in the Authorization HEADER (not the URL). A parent that renders
  // <LiveBrowserCapture> can pass the returned ticket as a `ticket` prop instead of the
  // long-lived JWT `token`. (BE mint + WS accept are wired; the Sessions-page parent
  // wiring is a deliberate follow-up — see the TD-0148 report.)
  sessionBrowserTicket: (sessionId: string) =>
    call<{ ticket: string; expires_in: number }>(`/sessions/${sessionId}/browser-ticket`, { method: "POST" }),
  captureSession: (id: string, cookies: unknown) =>
    call<{ status: string; session_id: string }>(`/sessions/${id}/capture`, { method: "POST", body: { cookies } }),
  // Revoke returns the server's OWN repair authority: `remediation_id` is non-null
  // exactly when the revoke captured a pending snapshot (at least one canonical owner),
  // and null for a proven zero-owner session. The CTA carries only that opaque id.
  revokeSession: async (id: string): Promise<SessionRevokeResult | null> => {
    const res = await call<{ ok: boolean; data: unknown }>(
      `/sessions/${id}/revoke`, { method: "POST" },
    );
    return parseSessionRevokeResult(res?.data);
  },
  // TD-0056 + package 2B: on-demand ground-truth portal liveness probe for one session.
  // The envelope stays `{ok,data}` (this route only) but `data` is the typed six-field
  // ProbeOutcome — there is NO `alive` boolean, because a two-valued field cannot express
  // `unknown` (which must block, not read as alive). Rate-limited server-side.
  probeSession: async (id: string): Promise<ProbeOutcome> => {
    const res = await call<{ ok: boolean; data: unknown }>(
      `/sessions/${id}/probe`, { method: "POST" },
    );
    const outcome = parseProbeOutcome(res?.data);
    if (!outcome) throw new Error("probe response is not a typed ProbeOutcome");
    return outcome;
  },
  // Package 2B remediation lifecycle. The client transports ONLY the opaque id: the
  // action, the target set, the owner and the resume route are read from the server
  // snapshot, never supplied here.
  getSessionRemediation: async (remediationId: string): Promise<SessionRemediation> => {
    const res = await call<{ ok: boolean; data: unknown }>(
      `/session-remediations/${encodeURIComponent(remediationId)}`,
    );
    const snapshot = parseSessionRemediation(res?.data);
    if (!snapshot) throw new Error("remediation response is not a typed SessionRemediation");
    return snapshot;
  },
  applySessionRemediation: async (
    remediationId: string,
    destination_session_key: string,
  ): Promise<RemediationApplyResult> => {
    const res = await call<{ ok: boolean; data: unknown }>(
      `/session-remediations/${encodeURIComponent(remediationId)}/apply`,
      { method: "POST", body: { destination_session_key } },
    );
    const applied = parseRemediationApplyResult(res?.data);
    if (!applied) throw new Error("apply response is not a typed RemediationApplyResult");
    return applied;
  },
  // Bind an existing login session to a fetch agent (attended) — lets the user fix a run
  // that failed "no bound login session" by choosing/creating a session for that step.
  bindSessionAgent: (id: string, agent_id: string) =>
    call<{ status: string; session_id: string; agent_id: string }>(`/sessions/${id}/bind-agent`, { method: "POST", body: { agent_id } }),
  // Re-login mints a NEW session id, so carry the OLD (expired) session's bindings —
  // recording→session_ref, workflow_session_bindings, session_agent_binding — onto the
  // fresh capture. Without this a re-logged-in session is orphaned and the run keeps
  // failing "no bound login session". `id` = new capture, `old_session_id` = replaced row.
  // `name_inherited` (session-name-continuity R-02): true when the old session carried a
  // CUSTOM name that was copied onto this fresh capture, so the FE can confirm it.
  inheritSessionBindings: (id: string, old_session_id: string) =>
    call<{ status: string; session_id: string; old_session_id: string; name_inherited: boolean; recordings: number; workflow_bindings: number; agent_bindings: number }>(`/sessions/${id}/inherit-from`, { method: "POST", body: { old_session_id } }),
  transferSessionOwner: (id: string, new_owner: string) =>
    call<{ status: string; session_id: string; new_owner: string }>(`/sessions/${id}/transfer-ownership`, { method: "POST", body: { new_owner } }),
  // Rename a session (T5/R-03). Owner-authorized; 422 on blank name.
  renameSession: (id: string, name: string) =>
    call<{ status: string; session_id: string; name: string }>(`/sessions/${id}`, { method: "PATCH", body: { name } }),
};
