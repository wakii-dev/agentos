// ── Recruit input form (part of Phase 1 of the ONE wizard workflow) ──────────
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent) alongside the recruit-phase
// split — the source upload (drag/drop + accept whitelist), the typed description,
// and the "Phân tích" (analyze) trigger. Presentational: every value arrives as a
// prop; the ANALYZE orchestration (POST /from-requirement, the async SSE wait,
// dispatch ANALYZE) stays in the host `handleAnalyze` (INV-1). `acceptExts` is passed
// in because the host still owns the ACCEPTED_EXTS constant (used by its file guard).
import type { Dispatch, RefObject, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Upload, X, AlertTriangle, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { type Analysis } from './draftReducer';

export interface RecruitInputFormProps {
  file: File | null;
  description: string;
  name: string;
  /** Gates the loading ETA + skeleton (shown only before the first analysis lands). */
  analysis: Analysis | null;
  loading: boolean;
  /** Accepted upload extensions (host owns the ACCEPTED_EXTS constant). */
  acceptExts: string[];
  fileInputRef: RefObject<HTMLInputElement | null>;
  handleFileChosen: (f: File | null) => void;
  handleFileRemove: () => void;
  setDescription: Dispatch<SetStateAction<string>>;
  /** Kick off analyze — the host orchestration (POST + SSE wait + dispatch), INV-1. */
  handleAnalyze: () => void;
}

export function RecruitInputForm({
  file,
  description,
  name,
  analysis,
  loading,
  acceptExts,
  fileInputRef,
  handleFileChosen,
  handleFileRemove,
  setDescription,
  handleAnalyze,
}: RecruitInputFormProps) {
  const intl = useIntl();
  return (
    <>
              {/* R-18/T-19: disclaimer escalated to text-sm + warning icon for visibility */}
              <div className="mb-3 flex items-start gap-2 rounded-md border border-status-warn-bg bg-status-warn-bg/30 px-3 py-2">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0 text-status-warn-text" aria-hidden="true" />
                <p className="text-sm text-status-warn-text">
                  <FormattedMessage id="team_creation.upload.disclaimer" />
                </p>
              </div>
              <div
                data-testid="phase-1-upload"
                className="border-2 border-dashed rounded-lg p-8 text-center cursor-pointer hover:border-primary/50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; }}
                onDrop={(e) => { e.preventDefault(); handleFileChosen(e.dataTransfer.files[0] ?? null); }}
                role="button"
                tabIndex={0}
                aria-label={intl.formatMessage({ id: 'team_creation.upload.cta' })}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click(); }}
              >
                <Upload className="mx-auto h-8 w-8 text-muted-foreground mb-2" />
                <p className="text-sm text-muted-foreground"><FormattedMessage id="team_creation.upload.dragdrop" /></p>
                <p className="text-[11px] text-muted-foreground mt-1"><FormattedMessage id="team_creation.upload.accept_hint" /></p>
              </div>
              {/* R-12/T-15: file row with remove button */}
              {file && (
                <div data-testid="upload-file-row" className="mt-3 flex items-center justify-between gap-2 rounded-md border border-line-soft bg-paper px-3 py-2 text-sm">
                  <div className="min-w-0 flex-1">
                    <span className="font-medium truncate block">{file.name}</span>
                    <span className="text-xs text-muted-foreground">{(file.size / 1024).toFixed(1)} KB</span>
                  </div>
                  <Button
                    data-testid="upload-file-remove"
                    size="icon"
                    variant="ghost"
                    onClick={handleFileRemove}
                    aria-label={intl.formatMessage({ id: 'team_creation.upload.remove_aria' })}
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
              )}
              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                accept={acceptExts.join(',')}
                onChange={(e) => handleFileChosen(e.target.files?.[0] ?? null)}
              />
              {/* R-11/T-14: textarea ergonomics — taller, resizable, char counter */}
              <div className="mt-3">
                <textarea
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm resize-y focus:outline-none focus:ring-2 focus:ring-ring min-h-[88px]"
                  rows={4}
                  maxLength={2000}
                  placeholder={intl.formatMessage({ id: 'team_creation.upload.description' })}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  aria-describedby="tc-desc-counter"
                />
                <p
                  id="tc-desc-counter"
                  data-testid="tc-desc-counter"
                  className={`mt-1 text-[11px] text-right ${
                    description.length >= 2000 ? 'text-status-err-text' :
                    description.length > 1500 ? 'text-status-warn-text' :
                    'text-muted-foreground'
                  }`}
                >
                  {description.length}/2000
                </p>
              </div>
              <Button className="mt-3" data-testid="tc-analyze" onClick={handleAnalyze} disabled={(!file && !description.trim()) || !name.trim() || loading}>
                {loading ? (
                  <><Loader2 className="mr-1 h-4 w-4 animate-spin" aria-hidden="true" />
                    <FormattedMessage id="team_creation.loading.analyzing" /></>
                ) : (
                  <FormattedMessage id="team_creation.upload.submit" />
                )}
              </Button>
              {loading && !analysis && (
                <p className="text-xs text-muted-foreground mt-2" aria-live="polite">
                  <FormattedMessage id="team_creation.loading.eta_long" />
                </p>
              )}

              {loading && !analysis && (
                <div className="mt-4 space-y-3">
                  <Skeleton className="h-6 w-32" />
                  <Skeleton className="h-24 w-full rounded-lg" />
                </div>
              )}
    </>
  );
}
