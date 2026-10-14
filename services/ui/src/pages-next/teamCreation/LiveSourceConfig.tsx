// Live fetch-source panel — the "model A" capability picker. On mount it loads the registry
// (api.listLiveCapabilities → GET /v1/teams/fetch/live-capabilities) and renders a dropdown of
// capabilities; choosing one renders a DYNAMIC param form built from that capability's declared
// params[] ({name,type,label,required,placeholder} + item_fields for arrays). needs_session
// capabilities surface a clear note + a CTA that REUSES the existing BindSessionDialog (the
// run-start session binding — not rebuilt). Save persists via setFetchSource(source='live',
// { access_method, params }); a 422 INVALID_FETCH_CONFIG surfaces inline (friendly-first).
import { useCallback, useEffect, useMemo, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Save, Plus, Trash2, KeyRound, Radio, Info } from 'lucide-react';
import { api, type LiveCapability, type LiveCapabilityParam } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { BindSessionDialog } from '@/components/RunDetail/BindSessionDialog';
import { INPUT_CLS } from './opChainUi';
import type { SpecOperation } from '@/types/agent-spec';
import type { OnFetchSourceSaved } from './FetchSourceConfig';

type ItemRow = Record<string, string>;

// ── A single scalar field (string / number / date / boolean) ─────────────────
function ScalarField({ field, value, onChange, testid }: {
  field: LiveCapabilityParam; value: string; onChange: (v: string) => void; testid: string;
}) {
  const id = `live-param-${testid}`;
  if (field.type === 'boolean') {
    return (
      <label className="flex items-center gap-2 text-xs text-ink" htmlFor={id}>
        <input
          id={id} type="checkbox" data-testid={testid}
          checked={value === 'true'}
          onChange={(e) => onChange(e.target.checked ? 'true' : 'false')}
        />
        <span>{field.label}{field.required && <span className="text-status-err"> *</span>}</span>
      </label>
    );
  }
  const inputType = field.type === 'date' ? 'date' : 'text';
  return (
    <label className="flex flex-col gap-1" htmlFor={id}>
      <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
        {field.label}{field.required && <span className="text-status-err"> *</span>}
      </span>
      <input
        id={id} type={inputType} className={INPUT_CLS} value={value}
        inputMode={field.type === 'number' ? 'numeric' : undefined}
        placeholder={field.placeholder} data-testid={testid}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

// ── A repeatable array field (item_fields → one sub-form row per item) ────────
function ArrayField({ field, items, onChange, testid }: {
  field: LiveCapabilityParam; items: ItemRow[]; onChange: (next: ItemRow[]) => void; testid: string;
}) {
  const intl = useIntl();
  const subFields = field.item_fields ?? [];
  return (
    <div className="flex flex-col gap-1.5" data-testid={testid}>
      <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
        {field.label}{field.required && <span className="text-status-err"> *</span>}
      </span>
      {items.map((row, i) => (
        <div key={i} className="flex flex-wrap items-end gap-1.5 rounded-md border border-line-soft/70 p-2">
          {subFields.map((sf) => (
            <label key={sf.name} className="flex flex-1 min-w-[120px] flex-col gap-0.5" htmlFor={`${testid}-${i}-${sf.name}`}>
              <span className="text-[10px] text-muted-foreground">{sf.label}{sf.required && <span className="text-status-err"> *</span>}</span>
              <input
                id={`${testid}-${i}-${sf.name}`}
                className={INPUT_CLS}
                value={row[sf.name] ?? ''}
                placeholder={sf.placeholder}
                data-testid={`${testid}-${i}-${sf.name}`}
                onChange={(e) => onChange(items.map((r, j) => (j === i ? { ...r, [sf.name]: e.target.value } : r)))}
              />
            </label>
          ))}
          <Button
            type="button" size="sm" variant="ghost" className="h-7 w-7 p-0"
            aria-label={intl.formatMessage({ id: 'fetch_source.live.remove_item', defaultMessage: 'Xoá mục' })}
            data-testid={`${testid}-remove-${i}`}
            onClick={() => onChange(items.filter((_, j) => j !== i))}
          >
            <Trash2 className="h-3 w-3" aria-hidden="true" />
          </Button>
        </div>
      ))}
      <button
        type="button" className="self-start text-[11px] text-accent hover:underline"
        data-testid={`${testid}-add`}
        onClick={() => onChange([...items, Object.fromEntries(subFields.map((sf) => [sf.name, '']))])}
      >
        <Plus className="inline h-3 w-3" aria-hidden="true" />{' '}
        <FormattedMessage id="fetch_source.live.add_item" defaultMessage="Thêm mục" />
      </button>
    </div>
  );
}

interface LiveSourceConfigProps {
  sessionId: string;
  agentId: string;
  op: SpecOperation;
  onSaved?: OnFetchSourceSaved;
}

export function LiveSourceConfig({ sessionId, agentId, op, onSaved }: LiveSourceConfigProps) {
  const intl = useIntl();
  const p = (op.params ?? {}) as Record<string, unknown>;
  const seededMethod = typeof p.access_method === 'string' ? p.access_method : '';
  const seededParams = (p.params && typeof p.params === 'object' ? p.params : {}) as Record<string, unknown>;

  const [caps, setCaps] = useState<LiveCapability[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [accessMethod, setAccessMethod] = useState(seededMethod);
  // Per-param value store: scalars are strings, array params are ItemRow[].
  const [scalars, setScalars] = useState<Record<string, string>>({});
  const [arrays, setArrays] = useState<Record<string, ItemRow[]>>({});
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [bindOpen, setBindOpen] = useState(false);

  // Load the capability registry once on mount.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    Promise.resolve()
      .then(() => api.listLiveCapabilities())
      .then((r) => { if (!cancelled) setCaps(r.capabilities ?? []); })
      .catch((e) => { if (!cancelled) setLoadError(formatApiError(e, intl)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [intl]);

  const selected = useMemo(() => caps.find((c) => c.id === accessMethod) ?? null, [caps, accessMethod]);

  // Seed the param values from the op (or reset) whenever the selected capability resolves.
  // Done as a render-phase reconciliation keyed by access_method so a switch re-seeds cleanly.
  const [seededFor, setSeededFor] = useState<string | null>(null);
  if (selected && seededFor !== selected.id) {
    setSeededFor(selected.id);
    const nextScalars: Record<string, string> = {};
    const nextArrays: Record<string, ItemRow[]> = {};
    const src = selected.id === seededMethod ? seededParams : {};
    for (const param of selected.params) {
      if (param.type === 'array') {
        const raw = Array.isArray(src[param.name]) ? (src[param.name] as unknown[]) : [];
        nextArrays[param.name] = raw.map((it) => {
          const obj = (it && typeof it === 'object' ? it : {}) as Record<string, unknown>;
          const row: ItemRow = {};
          for (const sf of param.item_fields ?? []) row[sf.name] = obj[sf.name] != null ? String(obj[sf.name]) : '';
          return row;
        });
      } else {
        const v = src[param.name];
        nextScalars[param.name] = v != null ? String(v) : '';
      }
    }
    setScalars(nextScalars);
    setArrays(nextArrays);
  }

  // Collect the declared params into the canonical { params } payload.
  const collectParams = useCallback((): Record<string, unknown> => {
    if (!selected) return {};
    const out: Record<string, unknown> = {};
    for (const param of selected.params) {
      if (param.type === 'array') {
        const rows = arrays[param.name] ?? [];
        // Drop fully-empty rows so an untouched repeatable doesn't send blank objects.
        const cleaned = rows.filter((r) => Object.values(r).some((v) => String(v).trim() !== ''));
        if (cleaned.length) out[param.name] = cleaned;
      } else if (param.type === 'boolean') {
        out[param.name] = scalars[param.name] === 'true';
      } else {
        const v = (scalars[param.name] ?? '').trim();
        if (v !== '') out[param.name] = param.type === 'number' && Number.isFinite(Number(v)) ? Number(v) : v;
      }
    }
    return out;
  }, [selected, scalars, arrays]);

  const save = useCallback(async () => {
    if (!sessionId || !accessMethod) return;
    setSaving(true);
    setSaveError(null);
    try {
      const r = await api.setFetchSource(sessionId, agentId, op.id, 'live', {
        access_method: accessMethod, params: collectParams(),
      });
      onSaved?.(r);
    } catch (e) {
      setSaveError(formatApiError(e, intl));
    } finally {
      setSaving(false);
    }
  }, [sessionId, agentId, op.id, accessMethod, collectParams, onSaved, intl]);

  if (op.kind !== 'fetch' || String(p.source) !== 'live') return null;

  const triggerId = `live-capability-${agentId}-${op.id}`;

  return (
    <div className="space-y-2.5" data-testid={`live-config-${agentId}-${op.id}`}>
      {loading ? (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground" data-testid={`live-loading-${agentId}`}>
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          <FormattedMessage id="fetch_source.live.loading" defaultMessage="Đang tải danh sách năng lực…" />
        </p>
      ) : loadError ? (
        <p className="text-xs text-status-err" role="alert" data-testid={`live-load-error-${agentId}`}>{loadError}</p>
      ) : (
        <>
          <label className="flex flex-col gap-1" htmlFor={triggerId}>
            <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
              <FormattedMessage id="fetch_source.live.capability_label" defaultMessage="Năng lực kết nối" />
            </span>
            <Select value={accessMethod || undefined} onValueChange={(v) => setAccessMethod(v)}>
              <SelectTrigger id={triggerId} className={INPUT_CLS} data-testid={`live-capability-select-${agentId}`}>
                <SelectValue placeholder={intl.formatMessage({ id: 'fetch_source.live.capability_placeholder', defaultMessage: 'Chọn năng lực…' })} />
              </SelectTrigger>
              <SelectContent>
                {caps.map((c) => (
                  <SelectItem key={c.id} value={c.id} data-testid={`live-capability-option-${c.id}`}>
                    {c.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>

          {!selected && (
            <p className="flex items-start gap-1.5 text-[11px] text-muted-foreground" data-testid={`live-choose-first-${agentId}`}>
              <Radio className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
              <FormattedMessage id="fetch_source.live.choose_first" defaultMessage="Chọn một năng lực để cấu hình tham số." />
            </p>
          )}

          {selected && (
            <div className="space-y-2.5" data-testid={`live-selected-${agentId}`}>
              {selected.description && (
                <p className="text-[11px] text-muted-foreground">{selected.description}</p>
              )}

              {selected.needs_session && (
                <div className="rounded-md border border-status-warn-bg bg-status-warn-bg/20 p-2 space-y-1.5" data-testid={`live-needs-session-${agentId}`}>
                  <p className="flex items-start gap-1.5 text-[11px] text-status-warn-text">
                    <Info className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
                    <FormattedMessage
                      id="fetch_source.live.needs_session_note"
                      defaultMessage="Năng lực này cần một phiên đăng nhập đã liên kết — nếu chưa có, lượt chạy sẽ dừng an toàn cho tới khi bạn liên kết phiên."
                    />
                  </p>
                  <Button
                    type="button" size="sm" variant="outline" className="h-7 text-xs"
                    data-testid={`live-bind-session-${agentId}`}
                    onClick={() => setBindOpen(true)}
                  >
                    <KeyRound className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                    <FormattedMessage id="fetch_source.live.bind_session" defaultMessage="Liên kết phiên đăng nhập" />
                  </Button>
                </div>
              )}

              {/* Dynamic param form built from the capability's declared params. */}
              {selected.params.map((param) => (
                <div key={param.name}>
                  {param.type === 'array' ? (
                    <ArrayField
                      field={param}
                      items={arrays[param.name] ?? []}
                      onChange={(next) => setArrays((s) => ({ ...s, [param.name]: next }))}
                      testid={`live-param-array-${agentId}-${param.name}`}
                    />
                  ) : (
                    <ScalarField
                      field={param}
                      value={scalars[param.name] ?? ''}
                      onChange={(v) => setScalars((s) => ({ ...s, [param.name]: v }))}
                      testid={`live-param-${agentId}-${param.name}`}
                    />
                  )}
                </div>
              ))}

              {saveError && <p className="text-[11px] text-status-err" role="alert" data-testid={`live-config-error-${agentId}`}>{saveError}</p>}

              <Button
                type="button" size="sm" className="h-8 text-xs"
                disabled={saving || !sessionId || !accessMethod}
                data-testid={`live-config-save-${agentId}`}
                onClick={() => void save()}
              >
                {saving ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Save className="mr-1 h-3.5 w-3.5" aria-hidden="true" />}
                <FormattedMessage id="fetch_source.live.save" defaultMessage="Lưu kết nối trực tiếp" />
              </Button>
            </div>
          )}
        </>
      )}

      {/* Reuse the existing session-bind flow (lazy-mounted so its sessions query only runs when
          the user opens it). returnTo brings the user back here after capturing a new session. */}
      {bindOpen && (
        <BindSessionDialog
          open={bindOpen}
          onClose={() => setBindOpen(false)}
          agentId={agentId}
          returnTo={typeof window !== 'undefined' ? window.location.pathname + window.location.search : undefined}
          onBound={() => setBindOpen(false)}
        />
      )}
    </div>
  );
}
