import { useCallback, useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import { useMutation, useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { ChevronLeft, ChevronRight, Download } from 'lucide-react';
import { api } from '@/lib/api';
import { Skeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { PageHeader } from '@/components/composite/PageHeader';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { fadeInUp, stagger } from '@/lib/motion';

/* ── Types ─────────────────────────────────────────────────────────────── */

interface Question {
  id: string;
  axis: string;
  text: string;
  guidance: string;
}

interface QuestionsData {
  axes: string[];
  questions: Question[];
}

interface AxisScore {
  axis: string;
  score: number;
  level: number;
  recommendation: string;
}

interface ScoreResponse {
  organization_name: string;
  overall_score: number;
  overall_level: number;
  axis_scores: AxisScore[];
  recommendations: string[];
}

/* ── Radar Chart (SVG) ─────────────────────────────────────────────────── */

function RadarChart({ scores }: { scores: AxisScore[] }) {
  const cx = 150, cy = 150, r = 120;
  const n = scores.length;
  if (n === 0) return null;

  const angleStep = (2 * Math.PI) / n;

  const points = scores.map((s, i) => {
    const angle = -Math.PI / 2 + i * angleStep;
    const ratio = s.score / 5;
    return { x: cx + r * ratio * Math.cos(angle), y: cy + r * ratio * Math.sin(angle) };
  });

  const polygon = points.map(p => `${p.x},${p.y}`).join(' ');

  // Grid circles
  const gridCircles = [1, 2, 3, 4, 5].map(level => (
    <circle key={level} cx={cx} cy={cy} r={r * level / 5}
      className="fill-none stroke-line-soft" strokeWidth={0.5} />
  ));

  // Axis lines + labels
  const axisLines = scores.map((s, i) => {
    const angle = -Math.PI / 2 + i * angleStep;
    const x2 = cx + r * Math.cos(angle);
    const y2 = cy + r * Math.sin(angle);
    const lx = cx + (r + 18) * Math.cos(angle);
    const ly = cy + (r + 18) * Math.sin(angle);
    return (
      <g key={s.axis}>
        <line x1={cx} y1={cy} x2={x2} y2={y2} className="stroke-line-soft" strokeWidth={0.5} />
        <text x={lx} y={ly} textAnchor="middle" dominantBaseline="middle"
          className="fill-ink text-[11px] font-medium">{s.axis}</text>
      </g>
    );
  });

  return (
    <svg viewBox="0 0 300 300" className="w-full max-w-[320px] mx-auto">
      {gridCircles}
      {axisLines}
      <polygon points={polygon} className="fill-accent-soft/40 stroke-accent" strokeWidth={2} />
      {points.map((p, i) => (
        <circle key={i} cx={p.x} cy={p.y} r={4} className="fill-accent stroke-paper" strokeWidth={1.5} />
      ))}
    </svg>
  );
}

/* ── Main Component ────────────────────────────────────────────────────── */

export default function Diagnostic() {
  const intl = useIntl();
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [currentAxis, setCurrentAxis] = useState(0);
  const [orgName, setOrgName] = useState('');
  const [result, setResult] = useState<ScoreResponse | null>(null);

  const questionsQuery = useQuery<QuestionsData>({
    queryKey: ['diagnostic-questions'],
    queryFn: () => api.diagnosticQuestions(),
  });

  const scoreMutation = useMutation({
    mutationFn: (payload: { answers: { question_id: string; score: number }[]; organization_name: string }) =>
      api.diagnosticScore(payload),
    onSuccess: (data: ScoreResponse) => setResult(data),
  });

  const axes = useMemo(() => questionsQuery.data?.axes ?? [], [questionsQuery.data?.axes]);
  const questions = useMemo(() => questionsQuery.data?.questions ?? [], [questionsQuery.data?.questions]);
  const axisQuestions = useMemo(
    () => questions.filter(q => q.axis === axes[currentAxis]),
    [questions, axes, currentAxis],
  );

  const answeredCount = Object.keys(answers).length;
  const totalQuestions = questions.length;

  const handleScore = useCallback((qId: string, score: number) => {
    setAnswers(prev => ({ ...prev, [qId]: score }));
  }, []);

  const handleSubmit = useCallback(() => {
    const payload = Object.entries(answers).map(([question_id, score]) => ({ question_id, score }));
    scoreMutation.mutate({ answers: payload, organization_name: orgName });
  }, [answers, orgName, scoreMutation]);

  const handlePrint = useCallback(() => {
    window.print();
  }, []);

  /* ── Results view ──────────────────────────────────────────────────── */
  if (result) {
    return (
      <div className="flex flex-col gap-6 p-4 sm:p-6 max-w-4xl mx-auto print:p-0">
        <PageHeader
          title={intl.formatMessage({ id: 'diagnostic.results.title', defaultMessage: 'CASAN Diagnostic Results' })}
          subtitle={result.organization_name || undefined}
        />

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Radar */}
          <div className="rounded-xl border border-line-soft bg-paper p-4">
            <h3 className="text-sm font-semibold text-ink mb-3">
              {intl.formatMessage({ id: 'diagnostic.radar', defaultMessage: 'Maturity Radar' })}
            </h3>
            <RadarChart scores={result.axis_scores} />
          </div>

          {/* Overall */}
          <div className="rounded-xl border border-line-soft bg-paper p-4 flex flex-col justify-center items-center gap-3">
            <div className="text-5xl font-bold text-accent">{result.overall_score.toFixed(1)}</div>
            <div className="text-sm text-muted-foreground">
              {intl.formatMessage({ id: 'diagnostic.overallLevel', defaultMessage: 'Overall CASAN Level' })}: {result.overall_level}
            </div>
          </div>
        </div>

        {/* Per-axis table */}
        <div className="rounded-xl border border-line-soft bg-paper overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow className="bg-paper-2">
                <TableHead>{intl.formatMessage({ id: 'diagnostic.col.axis', defaultMessage: 'Axis' })}</TableHead>
                <TableHead className="text-center">{intl.formatMessage({ id: 'diagnostic.col.score', defaultMessage: 'Score' })}</TableHead>
                <TableHead className="text-center">{intl.formatMessage({ id: 'diagnostic.col.level', defaultMessage: 'Level' })}</TableHead>
                <TableHead>{intl.formatMessage({ id: 'diagnostic.col.recommendation', defaultMessage: 'Recommendation' })}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {result.axis_scores.map(a => (
                <TableRow key={a.axis}>
                  <TableCell className="font-medium text-ink">{a.axis}</TableCell>
                  <TableCell className="text-center text-ink">{a.score.toFixed(1)}</TableCell>
                  <TableCell className="text-center text-ink">{a.level}</TableCell>
                  <TableCell className="text-muted-foreground">{a.recommendation}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        {/* Actions */}
        <div className="flex gap-3 print:hidden">
          <Button onClick={handlePrint}>
            <Download size={16} className="mr-2" />
            {intl.formatMessage({ id: 'diagnostic.exportPdf', defaultMessage: 'Export PDF' })}
          </Button>
          <Button variant="outline" onClick={() => setResult(null)}>
            {intl.formatMessage({ id: 'diagnostic.retake', defaultMessage: 'Retake Assessment' })}
          </Button>
        </div>
      </div>
    );
  }

  /* ── Questionnaire view ────────────────────────────────────────────── */
  if (questionsQuery.isLoading) return (
    <div className="flex flex-col gap-4 p-4 sm:p-6 max-w-3xl mx-auto">
      <Skeleton className="h-8 w-64" />
      <Skeleton className="h-4 w-96" />
      <Skeleton className="h-48 w-full rounded-lg" />
      <Skeleton className="h-48 w-full rounded-lg" />
    </div>
  );
  if (questionsQuery.error) return (
    <div className="p-4 sm:p-6 max-w-3xl mx-auto">
      <ErrorState message={(questionsQuery.error as Error).message} onRetry={() => questionsQuery.refetch()} />
    </div>
  );
  if (axes.length === 0) return (
    <div className="p-4 sm:p-6 max-w-3xl mx-auto">
      <EmptyState
        icon={<EmptyIllustration variant="list" />}
        title={intl.formatMessage({ id: 'diagnostic.empty', defaultMessage: 'No diagnostic questions available' })}
      />
    </div>
  );

  return (
    <motion.div className="flex flex-col gap-4 sm:gap-6 p-4 sm:p-6 max-w-3xl mx-auto" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'diagnostic.title', defaultMessage: 'CASAN Diagnostic Assessment' })}
          subtitle={intl.formatMessage({ id: 'diagnostic.subtitle', defaultMessage: '40 questions across 8 dimensions — score your AI maturity' })}
        />
      </motion.div>

      {/* Org name */}
      <div className="flex flex-col gap-1">
        <label htmlFor="org-name" className="text-sm font-medium text-ink">
          {intl.formatMessage({ id: 'diagnostic.orgName', defaultMessage: 'Organization Name' })}
        </label>
        <Input id="org-name" type="text" value={orgName} onChange={e => setOrgName(e.target.value)}
          placeholder="e.g. FPT Retail" />
      </div>

      {/* Progress */}
      <div className="flex items-center gap-3">
        <div className="flex-1 h-2 rounded-full bg-paper-2 overflow-hidden">
          <div className="h-full bg-accent rounded-full transition-all" style={{ width: `${(answeredCount / totalQuestions) * 100}%` }} />
        </div>
        <span className="text-xs text-muted-foreground font-medium">{answeredCount}/{totalQuestions}</span>
      </div>

      {/* Axis tabs */}
      <div className="flex gap-1 overflow-x-auto pb-1">
        {axes.map((axis, i) => {
          const axisAnswered = questions.filter(q => q.axis === axis && answers[q.id]).length;
          return (
            <Button key={axis} variant={i === currentAxis ? 'default' : 'ghost'} size="sm" onClick={() => setCurrentAxis(i)}
              className="shrink-0">
              {axis} ({axisAnswered}/5)
            </Button>
          );
        })}
      </div>

      {/* Questions */}
      <div className="flex flex-col gap-4">
        {axisQuestions.map((q, qi) => (
          <motion.div key={q.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: qi * 0.05 }}
            className="rounded-xl border border-line-soft bg-paper p-4">
            <p className="text-sm font-medium text-ink mb-1">{q.text}</p>
            <p className="text-xs text-muted-foreground mb-3">{q.guidance}</p>
            <div className="flex gap-2">
              {[1, 2, 3, 4, 5].map(score => (
                <Button key={score} size="sm" variant={answers[q.id] === score ? 'default' : 'ghost'}
                  onClick={() => handleScore(q.id, score)}
                  className="w-9 h-9 rounded-lg text-sm font-semibold">
                  {score}
                </Button>
              ))}
            </div>
          </motion.div>
        ))}
      </div>

      {/* Navigation */}
      <div className="flex justify-between items-center pt-2">
        <Button variant="ghost" onClick={() => setCurrentAxis(Math.max(0, currentAxis - 1))} disabled={currentAxis === 0}>
          <ChevronLeft size={16} /> {intl.formatMessage({ id: 'diagnostic.previous', defaultMessage: 'Previous' })}
        </Button>

        {currentAxis < axes.length - 1 ? (
          <Button variant="ghost" onClick={() => setCurrentAxis(currentAxis + 1)}>
            {intl.formatMessage({ id: 'diagnostic.next', defaultMessage: 'Next' })} <ChevronRight size={16} />
          </Button>
        ) : (
          <Button onClick={handleSubmit} disabled={answeredCount < 8 || scoreMutation.isPending}>
            {scoreMutation.isPending ? 'Scoring...' : intl.formatMessage({ id: 'diagnostic.submit', defaultMessage: 'Calculate Score' })}
          </Button>
        )}
      </div>
    </motion.div>
  );
}
