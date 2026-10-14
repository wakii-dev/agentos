// R-06 persisted source-sample run + R-10 golden-fixture upload, extracted from
// OpChainEditor.tsx so that file stays under the 500-LOC guardrail. Owns its own upload
// state and lifts the dry-run RESULT up (onResult) so the editor can feed each step's
// R-3 column suggestions from the per-op preview. Every data-testid preserved.
import { useCallback, useEffect, useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Trash2, Upload, FlaskConical, Target } from 'lucide-react';
import { api } from '@/lib/api';
import type { IntakeDryRunResult } from '@/lib/api';
import type { SourceSample } from '@/lib/api/intakeTypes';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DryRunResult } from './DryRunResult';
import { INPUT_CLS, PickerLabel } from './opChainUi';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';
import { sourceSampleLabel, sourceSampleReady } from './sourceSampleReadiness';

export function DryRunPanel({
  sessionId, contracts, sourceSamples, onResult, onBeforeRun,
}: {
  sessionId: string;
  contracts: IntakeSourceContract[];
  sourceSamples: Record<string, SourceSample>;
  /** Lifts the dry-run result up so the editor derives R-3 upstream-column suggestions. */
  onResult: (result: IntakeDryRunResult | null) => void;
  onBeforeRun?: () => Promise<void>;
}) {
  const intl = useIntl();
  const [running, setRunning] = useState(false);
  const [dryRun, setDryRun] = useState<IntakeDryRunResult | null>(null);
  const [dryRunError, setDryRunError] = useState<string | null>(null);
  const ready = contracts.length > 0 && contracts.every((contract) =>
    sourceSampleReady(contract, sourceSamples[contract.sourceName]));
  const sampleRevision = JSON.stringify(contracts.map((contract) =>
    sourceSamples[contract.sourceName] ?? null));
  const revisionRef = useRef(sampleRevision);

  useEffect(() => {
    if (revisionRef.current === sampleRevision) return;
    revisionRef.current = sampleRevision;
    setDryRun(null);
    setDryRunError(null);
    onResult(null);
  }, [sampleRevision, onResult]);

  // ── R-10 golden-fixture state — the known-good/expected output + key columns + tol. ──
  const [expected, setExpected] = useState<File | null>(null);
  const [goldenKeys, setGoldenKeys] = useState('');
  const [goldenTolerance, setGoldenTolerance] = useState('');
  const expectedRef = useRef<HTMLInputElement | null>(null);
  const goldenRef = useRef({ expected, goldenKeys, goldenTolerance });

  useEffect(() => {
    const previous = goldenRef.current;
    if (previous.expected === expected && previous.goldenKeys === goldenKeys
      && previous.goldenTolerance === goldenTolerance) return;
    goldenRef.current = { expected, goldenKeys, goldenTolerance };
    setDryRun(null);
    onResult(null);
  }, [expected, goldenKeys, goldenTolerance, onResult]);

  const runDryRun = useCallback(async () => {
    if (!ready) return;
    const runRevision = revisionRef.current;
    setRunning(true);
    setDryRunError(null);
    setDryRun(null);
    onResult(null);
    try {
      await onBeforeRun?.();
      // R-10: when an expected (known-good) output is attached, ride it (+ key columns /
      // tolerance) so the BE also returns preview.golden — the keyed-tolerant diff.
      const res = await api.intakeDryRun(sessionId, { expected, goldenKeys, goldenTolerance });
      if (runRevision === revisionRef.current
        && goldenRef.current.expected === expected
        && goldenRef.current.goldenKeys === goldenKeys
        && goldenRef.current.goldenTolerance === goldenTolerance) {
        setDryRun(res);
        onResult(res);
      }
    } catch (e) {
      setDryRunError(formatApiError(e, intl, 'team_creation.intake.dryRun.error'));
    } finally {
      setRunning(false);
    }
  }, [sessionId, ready, expected, goldenKeys, goldenTolerance, intl, onResult, onBeforeRun]);

  return (
    <div className="rounded-md border border-line-soft bg-paper-2/40 p-3 space-y-3" data-testid="dry-run-panel">
      <div className="flex items-center gap-2">
        <FlaskConical className="h-4 w-4 text-accent shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <h5 className="text-sm font-semibold text-ink">
          <FormattedMessage id="team_creation.intake.dryRun.title" defaultMessage="Chạy thử với mẫu" />
        </h5>
      </div>
      <p className="text-xs text-muted-foreground">
        <FormattedMessage
          id="team_creation.intake.dryRun.standinHint"
          defaultMessage="Dùng dữ liệu mẫu đã tải tại từng nguồn để chạy thử các bước xử lý."
        />
      </p>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button" size="sm" className="h-8 text-xs"
          disabled={running || !ready}
          onClick={() => void runDryRun()}
          data-testid="dry-run-run"
        >
          {running
            ? <><Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                <FormattedMessage id="team_creation.intake.dryRun.running" defaultMessage="Đang chạy thử…" /></>
            : <FormattedMessage id="team_creation.intake.dryRun.run" defaultMessage="Chạy thử với mẫu" />}
        </Button>
      </div>

      <ul className="space-y-1.5 list-none" data-testid="dry-run-sample-list">
        {contracts.map((contract) => {
          const sample = sourceSamples[contract.sourceName];
          const isReady = sourceSampleReady(contract, sample);
          return (
            <li key={contract.sourceName} className="text-xs rounded border border-line-soft bg-surface-soft px-2 py-1" data-testid={`dry-run-source-${contract.sourceName}`}>
              <span className="font-medium">{contract.sourceName}</span>
              <span className="text-muted-foreground"> — {isReady
                ? sourceSampleLabel(sample)
                : intl.formatMessage({ id: 'team_creation.intake.dryRun.missingSource', defaultMessage: 'Chưa có dữ liệu mẫu; tải lại tại nguồn này' })}
              </span>
            </li>
          );
        })}
      </ul>

      {/* ── R-10 golden-fixture verify: an OPTIONAL "expected result" upload. When
          attached, the dry-run also returns a keyed-tolerant diff (match% + 3 buckets)
          so the test run is an OBJECTIVE golden test, not just an "it ran" green. ── */}
      <div className="rounded-md border border-dashed border-line-soft/80 p-2.5 space-y-2" data-testid="golden-panel">
        <div className="flex items-center gap-2">
          <Target className="h-3.5 w-3.5 text-accent shrink-0" strokeWidth={1.75} aria-hidden="true" />
          <span className="text-xs font-semibold text-ink">
            <FormattedMessage id="team_creation.intake.golden.title" defaultMessage="Đối chiếu với kết quả mong muốn" />
          </span>
        </div>
        <p className="text-[11px] text-muted-foreground">
          <FormattedMessage
            id="team_creation.intake.golden.hint"
            defaultMessage="Tùy chọn: tải lên kết quả đúng đã biết (ví dụ bảng làm tay tháng trước). Lần chạy thử sẽ so kết quả thực tế với nó và hiện tỷ lệ khớp % cùng các dòng lệch chính xác."
          />
        </p>
        <div className="flex flex-wrap items-end gap-2">
          <input
            ref={expectedRef}
            type="file"
            accept=".csv,.tsv,.txt,.xlsx,.xls,.zip"
            className="hidden"
            data-testid="golden-expected-input"
            onChange={(e) => setExpected(e.target.files?.[0] ?? null)}
          />
          <Button
            type="button" size="sm" variant="outline" className="h-8 text-xs"
            onClick={() => expectedRef.current?.click()}
            data-testid="golden-add-expected"
          >
            <Upload className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            <FormattedMessage id="team_creation.intake.golden.addExpected" defaultMessage="Thêm file kết quả mong muốn" />
          </Button>
          {expected && (
            <span className="flex items-center gap-1.5" data-testid="golden-expected-name">
              <Badge variant="outline" className="text-[10px] px-1.5 py-0 font-normal">{expected.name}</Badge>
              <Button
                type="button" size="sm" variant="ghost"
                className="h-6 w-6 p-0 text-muted-foreground hover:text-status-err-text"
                onClick={() => { setExpected(null); if (expectedRef.current) expectedRef.current.value = ''; }}
                data-testid="golden-clear-expected"
                aria-label="remove-expected"
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
              </Button>
            </span>
          )}
        </div>
        {/* The key columns + tolerance only matter once an expected file is attached. */}
        {expected && (
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1">
              <PickerLabel id="team_creation.intake.golden.keys" defaultMessage="Cột khoá (ngăn cách bằng dấu phẩy)" />
              <input
                className={INPUT_CLS}
                data-testid="golden-keys"
                value={goldenKeys}
                placeholder={intl.formatMessage({ id: 'team_creation.intake.golden.keysPlaceholder', defaultMessage: 'Số HĐ, Ký hiệu' })}
                onChange={(e) => setGoldenKeys(e.target.value)}
              />
              <span className="text-[10px] text-muted-foreground max-w-[260px]">
                <FormattedMessage id="team_creation.intake.golden.keysHint" defaultMessage="Mặc định là cột khoá gộp / cột đầu tiên. Các dòng được khớp theo những cột này (bỏ qua thứ tự)." />
              </span>
            </label>
            <label className="flex flex-col gap-1">
              <PickerLabel id="team_creation.intake.golden.tolerance" defaultMessage="Sai số cho phép (số tiền)" />
              <input
                className={`${INPUT_CLS} w-24`}
                data-testid="golden-tolerance"
                inputMode="decimal"
                value={goldenTolerance}
                placeholder="0.01"
                onChange={(e) => setGoldenTolerance(e.target.value)}
              />
            </label>
          </div>
        )}
      </div>

      {dryRunError && (
        <p className="text-sm text-status-err-text" role="alert" data-testid="dry-run-error">{dryRunError}</p>
      )}

      {dryRun && <DryRunResult result={dryRun} />}
    </div>
  );
}
