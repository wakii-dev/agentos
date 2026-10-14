import { useCallback, useEffect, useState } from 'react';
import { useIntl } from 'react-intl';
import { api } from '@/lib/api';
import type { SampleColumnsResponse, SlotData, SourceSample } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { SampleUploader } from './OpRowParts';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';
import { useSlotSamples } from './useSlotSamples';

interface IntakeSourceUploaderProps {
  opIndex: number;
  isMultiSource: boolean;
  contract: IntakeSourceContract;
  columns: Record<string, SampleColumnsResponse>;
  sessionId: string;
  sourceUrl?: string;
  sample?: SourceSample;
  onSourceSamplesChange?: (samples?: Record<string, SourceSample>) => Promise<void>;
  onSourceUrlSave: (sourceName: string, url: string) => Promise<void>;
  onSlotChange: (key: string, slot: SampleColumnsResponse | null) => void;
  registerOpener?: (open?: () => void) => void;
}

/** Stateful uploader for exactly one intake source. */
export function IntakeSourceUploader({
  opIndex, isMultiSource, contract, columns, sessionId, sourceUrl = '', sample,
  onSourceSamplesChange, onSourceUrlSave, onSlotChange, registerOpener,
}: IntakeSourceUploaderProps) {
  const intl = useIntl();
  const { sourceName, contentKind, inputMode } = contract;
  const slotId = `intake:${sourceName}`;
  const seeded = columns[slotId] as SlotData | undefined;
  const reportSlot = useCallback(
    (slot: SlotData | null) => onSlotChange(slotId, slot),
    [onSlotChange, slotId],
  );
  const { columns: detected, files, error, detect, remove, chooseSheet, sheetBusy } = useSlotSamples(
    sessionId, slotId, seeded ?? null, reportSlot, onSourceSamplesChange,
  );
  const documentFiles = (sample?.files ?? []).map((file) => ({ filename: file.filename, columns: [] }));
  const [documentError, setDocumentError] = useState<string | null>(null);
  const [urlDraft, setUrlDraft] = useState(sourceUrl);
  const [savedUrl, setSavedUrl] = useState(sourceUrl);
  const [urlError, setUrlError] = useState<string | null>(null);
  const [savingUrl, setSavingUrl] = useState(false);

  useEffect(() => {
    setUrlDraft(sourceUrl);
    setSavedUrl(sourceUrl);
  }, [sourceUrl]);

  const uploadDocument = useCallback(async (file: File) => {
    setDocumentError(null);
    try {
      const response = await api.upload(file, { sessionId, inputName: sourceName, contentKind: 'document' });
      await onSourceSamplesChange?.(response.source_samples as Record<string, SourceSample> | undefined);
    } catch (uploadError) {
      setDocumentError(formatApiError(uploadError, intl));
    }
  }, [intl, sessionId, sourceName, onSourceSamplesChange]);

  const removeDocument = useCallback(async (filename: string) => {
    setDocumentError(null);
    try {
      const response = await api.deleteSampleFile(sessionId, slotId, filename);
      await onSourceSamplesChange?.(response.source_samples);
    } catch (deleteError) {
      setDocumentError(formatApiError(deleteError, intl, 'team_creation.intake.error.delete_failed'));
    }
  }, [intl, sessionId, slotId, onSourceSamplesChange]);

  const visibleError = inputMode === 'url' ? urlError : contentKind === 'document' ? documentError : error;
  return (
    <>
      {visibleError && (
        <p className="text-[11px] text-status-err" role="alert" data-testid={`op-sample-error-${isMultiSource ? `${opIndex}-${sourceName}` : opIndex}`}>
          {visibleError}
        </p>
      )}
      {inputMode === 'url' ? (
        <div className="flex flex-wrap items-center gap-2" data-testid={`source-url-control-${isMultiSource ? `${opIndex}-${sourceName}` : opIndex}`}>
          <Input
            type="url"
            className="min-w-64 flex-1"
            value={urlDraft}
            placeholder="https://example.com/document"
            aria-label={intl.formatMessage({
              id: 'team_creation.intake.sourceUrl',
              defaultMessage: 'URL thử nghiệm cho {source}',
            }, { source: sourceName })}
            onChange={(event) => { setUrlDraft(event.target.value); setUrlError(null); }}
          />
          <Button
            type="button"
            size="sm"
            disabled={savingUrl || !urlDraft.trim() || urlDraft.trim() === savedUrl.trim()}
            onClick={() => {
              setSavingUrl(true);
              setUrlError(null);
              void onSourceUrlSave(sourceName, urlDraft.trim())
                .then(() => setSavedUrl(urlDraft.trim()))
                .catch((saveError) => setUrlError(formatApiError(saveError, intl)))
                .finally(() => setSavingUrl(false));
            }}
          >
            {savingUrl
              ? intl.formatMessage({ id: 'common.saving', defaultMessage: 'Đang lưu…' })
              : intl.formatMessage({ id: 'common.save', defaultMessage: 'Lưu URL' })}
          </Button>
        </div>
      ) : inputMode === 'upload' || (contentKind === 'table' && inputMode === 'configured') ? (
        <SampleUploader
          sourceName={sourceName}
          detected={contentKind === 'document' ? [] : detected}
          uploadedFiles={contentKind === 'document' ? documentFiles : files}
          accept={contentKind === 'document' ? '.pdf,.docx,.html,.htm,.md,.markdown' : undefined}
          onFile={(file) => contentKind === 'document' ? void uploadDocument(file) : void detect(file, sourceName)}
          onDelete={(filename) => contentKind === 'document'
            ? void removeDocument(filename)
            : void remove(filename)}
          autoOpenRef={registerOpener}
          sheetUsed={contentKind === 'document' ? undefined : files[files.length - 1]?.sheet_used}
          sheetCount={contentKind === 'document'
            ? undefined
            : files[files.length - 1]?.sheets?.filter((sheet) => sheet.visible).length}
          sheetNames={contentKind === 'document'
            ? undefined
            : files[files.length - 1]?.sheets?.filter((sheet) => sheet.visible).map((sheet) => sheet.name)}
          onChooseSheet={contentKind === 'document'
            ? undefined
            : (sheet) => void chooseSheet(sheet, files[files.length - 1]?.filename ?? '')}
          sheetBusy={sheetBusy}
        />
      ) : null}
    </>
  );
}
