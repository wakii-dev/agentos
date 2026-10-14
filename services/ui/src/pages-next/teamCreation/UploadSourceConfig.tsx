// Upload fetch-source panel — the run-time file source. A friendly note ("người chạy tải tệp
// mỗi lượt") plus the EXISTING R-4 per-source SampleUploader (reused from OpRowParts) so a sample
// file's columns are detected for the downstream pickers/dry-run. The source name + detected
// columns persist via setFetchSource(source='upload', { name, expected }). No new uploader —
// the same POST /intake/sample-columns primitive the intake step uses.
//
// TD-0002: refactored to use the shared `useSlotSamples` hook (detect/delete/restore),
// eliminating the 4 duplicate API→getIntake→setState blocks.
import { useCallback, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Save } from 'lucide-react';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { INPUT_CLS } from './opChainUi';
import { SampleUploader } from './OpRowParts';
import { useSlotSamples } from './useSlotSamples';
import type { SpecOperation } from '@/types/agent-spec';
import type { OnFetchSourceSaved } from './FetchSourceConfig';

interface UploadSourceConfigProps {
  sessionId: string;
  agentId: string;
  op: SpecOperation;
  onSaved?: OnFetchSourceSaved;
}

export function UploadSourceConfig({ sessionId, agentId, op, onSaved }: UploadSourceConfigProps) {
  const intl = useIntl();
  const p = (op.params ?? {}) as Record<string, unknown>;
  const [name, setName] = useState(String(p.name ?? ''));
  const [detecting, setDetecting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [documentFiles, setDocumentFiles] = useState<Array<{ filename: string; columns: string[] }>>([]);
  const isDocument = p.content_kind === 'document';

  const slotId = `agent:${agentId}:op:${op.id}`;

  // TD-0002: shared hook handles mount restore + detect + delete (no manual getIntake).
  const { columns, files, error: slotError, detect, remove } = useSlotSamples(sessionId, slotId);

  // Wrap detect with detecting spinner state (UI-only concern, not in the hook).
  const handleFile = useCallback(async (file: File) => {
    if (!sessionId) return;
    setDetecting(true);
    setSaveError(null);
    try {
      if (isDocument) {
        await api.upload(file, {
          sessionId,
          inputName: name.trim() || undefined,
          contentKind: 'document',
        });
        setDocumentFiles([{ filename: file.name, columns: [] }]);
      } else {
        await detect(file, name.trim());
      }
    } catch (e) {
      setSaveError(formatApiError(e, intl));
    } finally {
      setDetecting(false);
    }
  }, [sessionId, name, detect, isDocument, intl]);

  const save = useCallback(async () => {
    if (!sessionId) return;
    setSaving(true);
    setSaveError(null);
    try {
      const config: Record<string, unknown> = {};
      if (name.trim()) config.name = name.trim();
      if (columns.length) config.expected = columns;
      if (isDocument) config.content_kind = 'document';
      const r = await api.setFetchSource(sessionId, agentId, op.id, 'upload', config);
      onSaved?.(r);
    } catch (e) {
      setSaveError(formatApiError(e, intl));
    } finally {
      setSaving(false);
    }
  }, [sessionId, agentId, op.id, name, columns, isDocument, onSaved, intl]);

  if (op.kind !== 'fetch' || String(p.source) !== 'upload') return null;

  const displayError = slotError || saveError;

  return (
    <div className="space-y-2.5" data-testid={`upload-config-${agentId}-${op.id}`}>
      <p className="text-xs text-muted-foreground">
        <FormattedMessage
          id="fetch_source.upload.note"
          defaultMessage="Người chạy sẽ tải tệp lên ở mỗi lượt chạy. Tải một tệp mẫu để hệ nhận diện cột cho các bước sau."
        />
      </p>

      <label className="flex flex-col gap-1" htmlFor={`upload-name-${agentId}-${op.id}`}>
        <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
          <FormattedMessage id="fetch_source.upload.name_label" defaultMessage="Tên nguồn dữ liệu" />
        </span>
        <input
          id={`upload-name-${agentId}-${op.id}`}
          className={`${INPUT_CLS} max-w-xs`}
          value={name}
          data-testid={`upload-name-${agentId}`}
          placeholder={intl.formatMessage({ id: 'fetch_source.upload.name_placeholder', defaultMessage: 'VD: CQT, Báo cáo nội bộ' })}
          onChange={(e) => setName(e.target.value)}
        />
      </label>

      {/* Reused R-4 uploader — detects columns via POST /intake/sample-columns + shows them. */}
      <SampleUploader
        sourceName={name.trim() || intl.formatMessage({ id: 'fetch_source.upload.default_source', defaultMessage: 'nguồn này' })}
        detected={isDocument ? [] : columns}
        uploadedFiles={isDocument ? documentFiles : files}
        accept={isDocument ? '.pdf,.docx,.html,.htm,.md,.markdown' : undefined}
        onFile={(f) => void handleFile(f)}
        onDelete={(filename) => isDocument
          ? setDocumentFiles((current) => current.filter((f) => f.filename !== filename))
          : void remove(filename)}
      />

      {detecting && (
        <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground" data-testid={`upload-detecting-${agentId}`}>
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          <FormattedMessage id="fetch_source.upload.detecting" defaultMessage="Đang nhận diện cột…" />
        </p>
      )}

      {displayError && <p className="text-[11px] text-status-err" role="alert" data-testid={`upload-config-error-${agentId}`}>{displayError}</p>}

      <Button
        type="button"
        size="sm"
        className="h-8 text-xs"
        disabled={saving || !sessionId}
        data-testid={`upload-config-save-${agentId}`}
        onClick={() => void save()}
      >
        {saving ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Save className="mr-1 h-3.5 w-3.5" aria-hidden="true" />}
        <FormattedMessage id="fetch_source.upload.save" defaultMessage="Lưu cấu hình tải tệp" />
      </Button>
    </div>
  );
}
