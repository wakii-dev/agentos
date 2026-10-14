import { useCallback, useEffect, useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { AlertTriangle, Sparkles } from 'lucide-react';
import { api } from '@/lib/api';
import type { InferJoinResponse, JoinCandidate } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';

/** Discover join keys from the two exact persisted source samples. */
export function JoinSuggest({
  sessionId, leftSource, rightSource, ready, revision, kind, onPatch,
}: {
  sessionId: string;
  leftSource?: string;
  rightSource?: string;
  ready: boolean;
  revision: string;
  kind: 'join' | 'reconcile';
  onPatch: (params: Record<string, unknown>) => void;
}) {
  const intl = useIntl();
  const [cands, setCands] = useState<JoinCandidate[]>([]);
  const [agg, setAgg] = useState<InferJoinResponse['pre_join_aggregate']>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');
  const revisionRef = useRef(revision);

  useEffect(() => {
    if (revisionRef.current === revision) return;
    revisionRef.current = revision;
    setCands([]);
    setAgg(null);
    setErr('');
  }, [revision]);

  const run = useCallback(async () => {
    if (!ready || !leftSource || !rightSource) return;
    const runRevision = revisionRef.current;
    setLoading(true);
    setErr('');
    try {
      const res = await api.intakeInferJoin(sessionId, leftSource, rightSource);
      if (runRevision !== revisionRef.current) return;
      setCands(res.candidates ?? []);
      setAgg(res.pre_join_aggregate ?? null);
      if (!(res.candidates ?? []).length) {
        setErr(intl.formatMessage({ id: 'team_creation.intake.opChain.joinSuggest.noMatch', defaultMessage: 'Không tìm thấy khóa nối nào trùng giá trị giữa 2 tệp.' }));
      }
    } catch {
      if (runRevision !== revisionRef.current) return;
      setErr(intl.formatMessage({ id: 'team_creation.intake.opChain.joinSuggest.failed', defaultMessage: 'Không gợi ý được khóa nối.' }));
    } finally {
      setLoading(false);
    }
  }, [sessionId, leftSource, rightSource, ready, intl]);

  const pick = (candidate: JoinCandidate) => {
    const norm = candidate.normalize && candidate.normalize !== 'none'
      ? { key_normalize: [candidate.normalize] } : {};
    if (candidate.left_col === candidate.right_col) {
      onPatch(kind === 'reconcile'
        ? { key: [candidate.left_col], ...norm }
        : { on: [candidate.left_col], ...norm });
    } else if (kind === 'join') {
      onPatch({ left_on: [candidate.left_col], right_on: [candidate.right_col], ...norm });
    } else {
      onPatch({ key: [candidate.left_col], right_key: [candidate.right_col], ...norm });
    }
  };

  return (
    <div className="mb-2 rounded-md border border-dashed border-line-soft bg-paper-2/20 p-2" data-testid="join-suggest">
      <div className="flex items-center gap-2">
        <Button type="button" size="sm" variant="outline" className="h-7 text-xs"
          onClick={run} disabled={loading || !ready} data-testid="join-suggest-run">
          {loading ? (
            <FormattedMessage id="team_creation.intake.opChain.joinSuggest.running" defaultMessage="Đang dò…" />
          ) : (
            <span className="inline-flex items-center gap-1">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              <FormattedMessage id="team_creation.intake.opChain.joinSuggest.run" defaultMessage="Gợi ý khóa nối tự động" />
            </span>
          )}
        </Button>
        {!ready && <span className="text-[10px] text-muted-foreground">
          <FormattedMessage id="team_creation.intake.opChain.joinSuggest.missingSources" defaultMessage="Tải dữ liệu mẫu tại cả hai nguồn để dò khóa nối" />
        </span>}
      </div>
      {err && <p className="mt-1 text-[11px] text-status-err-text" data-testid="join-suggest-err">{err}</p>}
      {cands.length > 0 && (
        <ul className="mt-2 space-y-1 list-none" data-testid="join-suggest-list">
          {cands.slice(0, 4).map((candidate, index) => (
            <li key={`${candidate.left_col}-${candidate.right_col}-${index}`}>
              <button type="button" onClick={() => pick(candidate)} data-testid={`join-suggest-pick-${index}`}
                className="w-full text-left rounded border border-line-soft bg-paper px-2 py-1 text-xs hover:border-ring">
                <span className="font-medium">{candidate.left_col}</span>
                <span className="text-muted-foreground"> ↔ </span>
                <span className="font-medium">{candidate.right_col}</span>
                {candidate.normalize && candidate.normalize !== 'none' && (
                  <Badge variant="outline" className="ml-2 text-[9px] px-1 py-0">chuẩn hóa: {candidate.normalize}</Badge>
                )}
                <span className="ml-2 text-[10px] text-muted-foreground">khớp {candidate.overlap}</span>
              </button>
            </li>
          ))}
          {agg?.left && <li className="inline-flex items-center gap-1 text-[10px] text-muted-foreground" data-testid="join-suggest-agg">
            <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>Nên gộp (group-by-sum) theo <span className="font-medium">{agg.left.group_by}</span> ở tệp 1 trước khi nối.</span>
          </li>}
        </ul>
      )}
    </div>
  );
}
