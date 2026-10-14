import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { api } from '@/lib/api'; import { authToken } from '@/lib/authToken'; // TD-0071a: shared bearer accessor
import type { RecordingStep } from '@/types/api';
import {
  useBrowserStream,
  type BrowserStreamMessage,
} from '@/components/browser-capture/useBrowserStream';
import { useSelectOverlay } from '@/components/browser-capture/useSelectOverlay';
import { buildWsUrl } from '@/lib/runtimeConfig';
import {
  RECORDING_FORBIDDEN_CLOSE_CODE,
  RECORDING_LOST_CLOSE_CODE,
  RECORDING_ERROR_CONTENT,
  recordingHostOf,
  isUnknownHost,
  type RecordingPortal,
  type RecordingSessionOption,
  type RecordingStartError,
  type RecordingStatus,
} from './RecordingStudioModel';
import { RecordingStudioView } from './RecordingStudioView';
import { AddPortalForm } from '@/components/portals/AddPortalForm';

export default function RecordingStudio() {
  const { agentId } = useParams<{ agentId: string }>();
  const navigate = useNavigate();
  const intl = useIntl();
  // Preserve any team-creation return context (?from=teams&session=…) so it
  // survives the studio → review hop and the eventual redirect home.
  const [searchParams] = useSearchParams();
  const ctxQuery = searchParams.toString() ? `?${searchParams.toString()}` : '';
  const fromTeams = searchParams.get('from') === 'teams';

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  // Tracks whether the recording was finalized (saved via stop, or discarded),
  // so the unmount cleanup doesn't discard a recording the user already saved.
  const finalizedRef = useRef(false);
  const recordingIdRef = useRef<string | null>(null);
  // Synchronous in-flight guard: starting a recording (request + browser launch on the
  // pool) is slow; without this, a second click / double-Enter spawns a second session
  // → RECORDING_BUSY spam. Reset whenever the recording is no longer in-flight (effect below).
  const startingRef = useRef(false);
  const [steps, setSteps] = useState<RecordingStep[]>([]);
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const [targetUrl, setTargetUrl] = useState('');
  const [status, setStatus] = useState<RecordingStatus>('init');
  // R-2 graceful state-loss: when the live /stream WS closes with code 4010 the
  // recording state was wiped by an api restart. Surface a clear "re-record"
  // banner instead of a silent blank/no-browser screen.
  const [lostOnRestart, setLostOnRestart] = useState(false);
  // Surface a start failure (esp. 403 recording.manage on /start, or WS close 4003)
  // so the user sees WHY recording did not start, instead of a silent "Đã dừng".
  const [startError, setStartError] = useState<RecordingStartError | null>(null);
  // R-06/R-07: optionally reuse a previously-captured login session so the
  // recording browser lands already authenticated (no login steps recorded).
  const [sessions, setSessions] = useState<RecordingSessionOption[]>([]);
  const [sessionRef, setSessionRef] = useState('');
  // Portal catalog → resolve the login success_pattern for the typed target_url so the
  // BE auto-captures the login session during recording (without a success_pattern the
  // recording is born session-less and its replay can never authenticate).
  const [portals, setPortals] = useState<RecordingPortal[]>([]);
  // R-7 (spec portal-catalog-self-service): offer to register the typed host when it is
  // not catalogued yet. Controlled AddPortalForm dialog.
  const [addPortalOpen, setAddPortalOpen] = useState(false);

  // Match the typed target URL to a catalogued portal by host (scheme/path-agnostic),
  // so we can pass its success_pattern + show a "recognized" hint.
  const recognizedPortal = useMemo(() => {
    const host = recordingHostOf(targetUrl);
    if (!host) return null;
    return portals.find((pp) => {
      const ph = recordingHostOf(pp.login_url || '');
      return !!ph && (host === ph || host.endsWith('.' + ph) || ph.endsWith('.' + host));
    }) || null;
  }, [targetUrl, portals]);
  // R-7: a valid host that matches NO catalogued portal by EXACT canonical host → unknown
  // → offer registration. Uses exact host equality (mirrors the BE `_canonical_host`
  // dedup), NOT the fuzzy suffix match `recognizedPortal` uses for success_pattern
  // resolution — otherwise a subdomain/parent of a catalogued host would suppress the CTA
  // even though the BE would insert it as a new portal (spec R-7 acceptance).
  const unknownHost = useMemo(
    () => isUnknownHost(targetUrl, portals),
    [targetUrl, portals],
  );
  // The screencast WS is driven by the SHARED useBrowserStream core. `wsUrl` is set after
  // recordingStart returns the stream path; `connectKey` is bumped on every start so a
  // re-record reconnects even when the BE hands back the same ws_url string.
  const [wsUrl, setWsUrl] = useState<string | null>(null);
  const [connectKey, setConnectKey] = useState(0);

  // Shared select-overlay core. `send` comes from the stream below; break the cycle with a
  // ref-backed stable sender so the overlay can be declared before the stream.
  const sendRef = useRef<(msg: BrowserStreamMessage) => void>(() => {});
  const stableSend = useCallback((msg: BrowserStreamMessage) => sendRef.current(msg), []);
  const selectOverlay = useSelectOverlay(stableSend);

  // Shared screencast core (WS lifecycle + JPEG→canvas + input). Recording-specific lifecycle
  // (init/connecting/connected/stopped + 4010 re-record + step list) is wired via the callbacks.
  const { send, scale, disconnect } = useBrowserStream({
    wsUrl,
    canvasRef,
    connectKey,
    onOpen: () => setStatus('connected'),
    onClose: (code) => {
      setStatus('stopped');
      // R-2: api restart wiped the in-process recording → BE closes with 4010. The recording
      // can't be resumed; the only safe path is to re-record, so mark it finalized (no
      // discard-on-unmount of an already-dead recording) and show the re-record banner.
      if (code === RECORDING_LOST_CLOSE_CODE) {
        finalizedRef.current = true;
        setLostOnRestart(true);
      } else if (code === RECORDING_FORBIDDEN_CLOSE_CODE) {
        // The WS re-checks recording.manage at the stream gate; a denial here mirrors
        // the HTTP 403 on /start. Finalize (nothing to discard) + show the reason.
        finalizedRef.current = true;
        setStartError('forbidden');
      }
    },
    onError: () => setStatus('stopped'),
    onText: (msg: BrowserStreamMessage) => {
      if (selectOverlay.handleMessage(msg)) return;
      if (msg.type === 'step') setSteps((prev) => [...prev, msg.step as RecordingStep]);
    },
  });
  sendRef.current = send;

  // Manual start — user provides target URL first
  const startRecording = useCallback(async () => {
    if (!agentId || !targetUrl.trim()) return;
    if (startingRef.current) return;            // block a same-tick double-fire
    // #2: normalize + validate the target URL BEFORE launching a browser at it. A
    // scheme-less host ("report.frt.vn") makes Playwright fail Page.goto with
    // "invalid URL" → previously a silent blank/"stuck". Auto-prepend https:// when no
    // scheme, then hard-validate; reject clearly (invalid_url banner) if still invalid.
    let normalizedUrl = targetUrl.trim();
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(normalizedUrl)) normalizedUrl = `https://${normalizedUrl}`;
    try {
      const u = new URL(normalizedUrl);
      if (u.protocol !== 'http:' && u.protocol !== 'https:') throw new Error('unsupported scheme');
    } catch {
      setStartError('invalid_url');
      setStatus('stopped');
      return;
    }
    if (normalizedUrl !== targetUrl.trim()) setTargetUrl(normalizedUrl);  // reflect the normalized URL in the field
    startingRef.current = true;
    // Flip to 'connecting' BEFORE the slow await: this hides the start button (the
    // 'init' view) and shows the loading overlay immediately, so the user can't click
    // again during the request + browser-launch window.
    setLostOnRestart(false);
    setStartError(null);
    setStatus('connecting');
    try {
      const res = await api.recordingStart(agentId, {
        target_url: normalizedUrl,
        success_pattern: recognizedPortal?.success_pattern || null,
        session_ref: sessionRef || null,
        team_session_id: searchParams.get('session') || null,
      });
      setRecordingId(res.recording_id);
      recordingIdRef.current = res.recording_id;
      finalizedRef.current = false;

      // res.ws_url is a base-relative route → derive host/scheme from the runtime WS base (buildWsUrl); an absolute ws(s):// passes through.
      const basePath = res.ws_url.startsWith('ws') ? res.ws_url : buildWsUrl(res.ws_url);
      // TD-0148: short-lived scoped ticket (bearer in the HEADER) instead of the long-lived JWT in the URL; fall back to legacy ?token= on any failure (non-breaking).
      const sep = basePath.includes('?') ? '&' : '?';
      let q: string;
      try { q = `ticket=${encodeURIComponent((await api.recordingStreamTicket(agentId, res.recording_id)).ticket)}`; }
      catch { q = `token=${authToken() || ''}`; }
      setWsUrl(`${basePath}${sep}${q}`);
      setConnectKey((k) => k + 1);
    } catch (e) {
      setStatus('stopped');
      // Surface WHY start failed instead of a silent blank/"stuck": 403 = no permission,
      // 422 = NAVIGATION_FAILED (the target URL didn't load), else generic.
      const httpStatus = (e as { status?: number } | null)?.status;
      setStartError(httpStatus === 403 ? 'forbidden' : httpStatus === 422 ? 'nav_failed' : 'generic');
    }
  }, [agentId, targetUrl, sessionRef, recognizedPortal, searchParams]);

  // Release the in-flight guard whenever the recording is no longer starting/running,
  // so a later attempt (e.g. re-record after a stop) is allowed. Covers every stop path
  // (ws close/error, manual stop, the start catch) without scattering resets.
  useEffect(() => {
    if (status === 'stopped' || status === 'init') startingRef.current = false;
  }, [status]);

  // R-2: re-record after a state-loss. Clears the lost banner and reuses the
  // existing start-recording handler (the target URL the user already entered is
  // still in state, so this re-opens a fresh recording session in one tap).
  const handleReRecord = useCallback(() => {
    setLostOnRestart(false);
    void startRecording();
  }, [startRecording]);

  // Load the user's captured sessions for the reuse picker (owner-scoped by BE).
  useEffect(() => {
    let alive = true;
    api.listSessions()
      .then((rows) => { if (alive) setSessions((rows as unknown as RecordingSessionOption[]).filter((s) => s.status === 'captured')); })
      .catch(() => { /* no sessions / not authorized — picker stays empty */ });
    return () => { alive = false; };
  }, []);

  // Load the portal catalog so a recognized target URL passes its login success_pattern
  // (best-effort: if the catalog is unavailable the recording still works, and the BE
  // also auto-derives the pattern as a backstop). Reusable so R-7 can refetch after add.
  const reloadPortals = useCallback(() => {
    api.portalCatalog()
      .then((rows) => setPortals((rows as RecordingPortal[]) || []))
      .catch(() => { /* catalog unavailable — BE backstop still applies */ });
  }, []);
  useEffect(() => {
    let alive = true;
    api.portalCatalog()
      .then((rows) => { if (alive) setPortals((rows as RecordingPortal[]) || []); })
      .catch(() => { /* catalog unavailable — BE backstop still applies */ });
    return () => { alive = false; };
  }, []);

  const handleStop = useCallback(async () => {
    if (!agentId || !recordingId) return;
    finalizedRef.current = true;  // saved — don't discard on unmount
    disconnect();
    setStatus('stopped');
    await api.recordingStop(agentId, recordingId);
    navigate(`/builder/agents/${agentId}/recordings/${recordingId}/review${ctxQuery}`);
  }, [agentId, recordingId, navigate, ctxQuery, disconnect]);

  // Discard: abandon the recording WITHOUT saving and unbind the session it was
  // taught with (so a thrown-away draft never leaves the agent able to read it).
  const handleDiscard = useCallback(async () => {
    if (!agentId || !recordingId) return;
    finalizedRef.current = true;
    disconnect();
    setStatus('stopped');
    try {
      await api.recordingDiscard(agentId, recordingId);
    } catch { /* best-effort — unmount cleanup is the backstop */ }
    // From the teams/new teach flow, a discard should land back on Đề xuất via the
    // ?session= anchor (nothing taught) rather than the standalone agent page.
    const teamSession = searchParams.get('session');
    navigate(fromTeams ? (teamSession ? `/teams/new?session=${encodeURIComponent(teamSession)}` : '/teams') : `/builder/agents/${agentId}`);
  }, [agentId, recordingId, navigate, fromTeams, searchParams, disconnect]);

  // Keyboard: Escape stops recording
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') handleStop();
    };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, [handleStop]);

  // Backstop: if the user navigates away without stopping (saving), discard the
  // in-flight recording so its bind-on-capture session binding is cleaned up.
  useEffect(() => {
    return () => {
      if (agentId && recordingIdRef.current && !finalizedRef.current) {
        api.recordingDiscard(agentId, recordingIdRef.current).catch(() => { /* best-effort */ });
      }
    };
  }, [agentId]);

  const handleStartErrorAction = useCallback(() => {
    const kind = startError;
    setStartError(null);
    if (!kind) return;
    if (RECORDING_ERROR_CONTENT[kind].dismiss) setStatus('init');
    else void startRecording();
  }, [startError, startRecording]);

  return (
    <>
      <RecordingStudioView
        canvasRef={canvasRef}
        intl={intl}
        lostOnRestart={lostOnRestart}
        startError={startError}
        targetUrl={targetUrl}
        status={status}
        recognizedPortal={recognizedPortal}
        unknownHost={unknownHost}
        onRegisterHost={() => setAddPortalOpen(true)}
        sessions={sessions}
        sessionRef={sessionRef}
        steps={steps}
        selectOverlay={selectOverlay}
        send={send}
        scale={scale}
        onTargetUrlChange={setTargetUrl}
        onSessionRefChange={setSessionRef}
        onStart={() => { void startRecording(); }}
        onReRecord={handleReRecord}
        onStartErrorAction={handleStartErrorAction}
        onDiscard={() => { void handleDiscard(); }}
        onStop={() => { void handleStop(); }}
      />
      <AddPortalForm
        open={addPortalOpen}
        onOpenChange={setAddPortalOpen}
        intl={intl}
        prefillUrl={targetUrl}
        onAdded={() => reloadPortals()}
      />
    </>
  );
}
