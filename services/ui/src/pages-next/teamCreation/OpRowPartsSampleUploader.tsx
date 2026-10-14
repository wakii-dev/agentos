import { useEffect, useRef } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Upload, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';

// R-4 per-source sample uploader (surfaced on the consuming step card).
export function SampleUploader({
  sourceName, detected, uploadedFiles, onFile, onDelete, autoOpenRef, accept, sheetUsed, sheetCount,
  sheetNames, sheetsUsed, onChooseSheet, sheetBusy,
}: {
  sourceName: string;
  detected: string[];
  uploadedFiles?: Array<{ filename: string; columns: string[] }>;
  onFile: (file: File) => void;
  onDelete?: (filename: string) => void;
  autoOpenRef?: (open?: () => void) => void;
  accept?: string;
  /** spec excel-multi-sheet-selection R-4: the sheet the columns came from (null ⇒ not chosen). */
  sheetUsed?: string | null;
  /** Visible sheets of the latest workbook sample (undefined for CSV / no sample). */
  sheetCount?: number;
  /** R-2: visible sheet NAMES — with ``onChooseSheet`` this renders an inline sheet picker. */
  sheetNames?: string[];
  /** Every sheet picked when the workbook feeds the flow from several sheets. */
  sheetsUsed?: string[];
  /** Apply the sheet choice (one or more) for the uploaded workbook — no re-upload. */
  onChooseSheet?: (sheets: string[]) => void;
  sheetBusy?: boolean;
}) {
  const intl = useIntl();
  const fileRef = useRef<HTMLInputElement | null>(null);
  // spec excel-multi-sheet-selection R-2 — the inline sheet picker below lets the user choose
  // the sheet RIGHT WHERE the file was dropped. Every sheet's header is already on the
  // session, so switching costs no re-upload; waiting for the draft-build to ask left the
  // user looking at a file reported as having zero columns.
  const sheetGroupId = `sheet-pick-${(sourceName || 'source').replace(/\s+/g, '-')}`;
  // A workbook may feed the flow from SEVERAL sheets (a reference list + a data sheet) — each
  // ticked sheet becomes its own producer. The last ticked sheet cannot be un-ticked.
  const picked = sheetsUsed?.length ? sheetsUsed : sheetUsed ? [sheetUsed] : [];
  const toggleSheet = (name: string) => {
    const next = picked.includes(name) ? picked.filter((s) => s !== name) : [...picked, name];
    if (next.length && onChooseSheet) onChooseSheet((sheetNames ?? []).filter((s) => next.includes(s)));
  };
  useEffect(() => {
    autoOpenRef?.(() => fileRef.current?.click());
    return () => autoOpenRef?.(undefined);
  }, [autoOpenRef]);
  const sourceKey = sourceName || 'source';
  return (
    <div
      className="rounded-md border border-dashed border-line-soft/80 bg-paper-2/20 p-2 space-y-1.5"
      data-testid={`sample-uploader-${sourceKey}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <input
          ref={fileRef}
          type="file"
          accept={accept ?? '.csv,.tsv,.txt,.xlsx,.xls,.zip'}
          className="hidden"
          data-testid={`sample-uploader-input-${sourceKey}`}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ''; }}
        />
        <Button
          type="button" size="sm" variant="outline" className="h-7 text-xs"
          onClick={() => fileRef.current?.click()}
          data-testid={`sample-uploader-btn-${sourceKey}`}
        >
          <Upload className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
          <FormattedMessage
            id="team_creation.intake.opChain.uploadForSource"
            defaultMessage="Tải tệp mẫu cho {source}"
            values={{ source: sourceName }}
          />
        </Button>
        {detected.length > 0 && (
          <span className="text-[10px] text-muted-foreground" data-testid={`sample-uploader-count-${sourceKey}`}>
            <FormattedMessage
              id="team_creation.intake.opChain.detectedCount"
              defaultMessage="{n} cột đã nhận"
              values={{ n: detected.length }}
            />
          </span>
        )}
      </div>
      <p className="text-[10px] text-muted-foreground">
        {intl.formatMessage({
          id: 'team_creation.intake.opChain.uploadWhy',
          defaultMessage: 'Tải tệp mẫu của từng nguồn để hệ lấy được tên cột — dùng để chọn/kiểm tra công thức trước khi chạy thật.',
        })}
      </p>
      {sheetNames && sheetNames.length > 1 && onChooseSheet ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground" id={sheetGroupId}>
            <FormattedMessage id="team_creation.intake.opChain.sheetPick" defaultMessage="Sheet dữ liệu" />
          </span>
          <div
            role="group"
            aria-labelledby={sheetGroupId}
            className="flex flex-wrap gap-2"
            data-testid={`sample-uploader-sheet-select-${sourceKey}`}
          >
            {sheetNames.map((name) => (
              <label key={name} className="flex items-center gap-1 text-[11px] text-ink">
                <input
                  type="checkbox"
                  checked={picked.includes(name)}
                  disabled={sheetBusy || (picked.length === 1 && picked[0] === name)}
                  onChange={() => toggleSheet(name)}
                  data-testid={`sample-uploader-sheet-${sourceKey}-${name}`}
                />
                {name}
              </label>
            ))}
          </div>
          <span className="text-[10px] text-muted-foreground" role="status">
            {sheetBusy ? (
              <FormattedMessage id="common.saving" defaultMessage="Đang lưu…" />
            ) : picked.length > 1 ? (
              <FormattedMessage
                id="team_creation.intake.opChain.sheetsUsed"
                defaultMessage="Đã dùng {n} sheet: {sheets}"
                values={{ n: picked.length, sheets: picked.join(', ') }}
              />
            ) : sheetUsed ? (
              <FormattedMessage
                id="team_creation.intake.opChain.sheetUsed"
                defaultMessage="Đã dùng sheet “{sheet}”"
                values={{ sheet: sheetUsed }}
              />
            ) : (
              <FormattedMessage
                id="team_creation.intake.opChain.sheetPickMulti"
                defaultMessage="Chọn một hoặc nhiều sheet — mỗi sheet thành một nguồn dữ liệu riêng."
              />
            )}
          </span>
        </div>
      ) : sheetCount !== undefined && sheetCount > 0 && (
        <p className="text-[10px] text-ink" role="status" data-testid={`sample-uploader-sheet-${sourceKey}`}>
          {sheetUsed ? (
            <FormattedMessage
              id="team_creation.intake.opChain.sheetUsed"
              defaultMessage="Đã dùng sheet “{sheet}”"
              values={{ sheet: sheetUsed }}
            />
          ) : (
            <FormattedMessage
              id="team_creation.intake.opChain.sheetPending"
              defaultMessage="Tệp có {n} sheet — hệ thống sẽ hỏi bạn chọn sheet khi dựng bản nháp."
              values={{ n: sheetCount }}
            />
          )}
        </p>
      )}

      {uploadedFiles && uploadedFiles.length > 0 && (
        <div className="space-y-1">
          <p className="text-[10px] uppercase tracking-wide text-muted-foreground">
            <FormattedMessage id="team_creation.intake.opChain.files_uploaded" defaultMessage="Tệp đã tải lên" />
          </p>
          <div className="space-y-1">
            {uploadedFiles.map(f => (
              <div
                key={f.filename}
                className="flex items-center justify-between gap-2 rounded border border-line-soft bg-surface-soft px-2 py-1"
                data-testid={`uploaded-file-${f.filename}`}
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[11px] text-ink" title={f.filename}>{f.filename}</p>
                  <p className="text-[10px] text-muted-foreground">
                    {f.columns?.length ?? 0} <FormattedMessage id="team_creation.intake.opChain.columns_count" defaultMessage="cột" />
                  </p>
                </div>
                {onDelete && (
                  <button
                    type="button"
                    onClick={() => onDelete(f.filename)}
                    className="shrink-0 rounded p-1 text-muted-foreground hover:bg-surface-container hover:text-ink"
                    aria-label={intl.formatMessage(
                      { id: 'team_creation.intake.opChain.delete_file', defaultMessage: 'Xóa {name}' },
                      { name: f.filename },
                    )}
                    data-testid={`delete-file-${f.filename}`}
                  >
                    <Trash2 className="h-3 w-3" aria-hidden="true" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {detected.length > 0 && (
        <SampleFileColumns columns={detected} testid={`sample-uploader-cols-${sourceKey}`} />
      )}
    </div>
  );
}

// Compact detected-column chip list shared by the uploader and dry-run surface.
export function SampleFileColumns({
  columns, testid, max = 12,
}: {
  columns: string[];
  testid: string;
  max?: number;
}) {
  if (columns.length === 0) return null;
  const shown = columns.slice(0, max);
  const overflow = columns.length - shown.length;
  return (
    <div className="mt-1 flex flex-wrap gap-1" data-testid={testid}>
      {shown.map((c) => (
        <Badge key={c} variant="outline" className="text-[9px] px-1 py-0 font-normal" title={c}>{c}</Badge>
      ))}
      {overflow > 0 && (
        <Badge
          variant="outline"
          className="text-[9px] px-1 py-0 font-normal text-muted-foreground"
          data-testid={`${testid}-overflow`}
        >
          <FormattedMessage id="team_creation.intake.opChain.moreColumns" defaultMessage="+{n} nữa" values={{ n: overflow }} />
        </Badge>
      )}
    </div>
  );
}
