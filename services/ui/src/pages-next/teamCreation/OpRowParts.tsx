// Reusable step-card parts for the intake op-chain (spec docs/specs/intake-opchain-ux.html):
//   R-3 ColumnCombobox — a choose-or-type column field (native <input list> + <datalist>),
//       replacing the closed <select>; a typed unknown column is always allowed.
//   R-4 SampleUploader — a per-SOURCE labelled uploader surfaced ON the step card that
//       reads that source; the empty-picker "—" becomes a CTA that opens it.
//   R-5 OrgLine — persona · Tổ(archetype) · Phòng(category), level WORDS from i18n.
// Extracted from OpChainEditor.tsx to keep that file under the 500-LOC guardrail.
import { useId } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { AlertTriangle, Users, ArrowLeft } from 'lucide-react';
import { archetypeGroupLabel } from '@/components/neon-flow/statusVisual';
import type { StepOrg } from './opChainHelpers';
export { SampleUploader, SampleFileColumns } from './OpRowPartsSampleUploader';

const INPUT_CLS =
  'h-8 rounded-md border border-line-soft bg-paper px-2 text-xs text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

// ── R-3 choose-or-type column combobox ───────────────────────────────────────
// A native <input list=…> bound to a <datalist> of suggestions — the user PICKS a
// suggested column OR TYPES a name unknown to every sample (always allowed; the
// dry-run later soft-warns if it proves missing). Zero new dependency. When there are
// no suggestions yet, an inline CTA (R-4) invites uploading a sample (`onUploadHint`).
export function ColumnCombobox({
  testid, value, suggestions, onChange, onUploadHint, placeholder, labelId, labelDefault, labelValues, suggestionLabels,
}: {
  testid: string;
  value: string;
  suggestions: string[];
  onChange: (next: string) => void;
  /** When set, an empty suggestion list renders the "upload a sample" CTA (R-4). */
  onUploadHint?: () => void;
  placeholder?: string;
  /** Optional field label rendered by the combobox itself (so the <label> wraps the
   * input directly — a11y-associated without the caller wrapping it). */
  labelId?: string;
  labelDefault?: string;
  /**
   * Interpolation values for `labelId` (e.g. `{ n: 1 }` for "Cột khóa từ nguồn {n}").
   * Backward-compatible: callers that pass none render the label unchanged. */
  labelValues?: Record<string, string | number>;
  /** spec intake-column-provenance-picker R-3: optional map { column → label } for showing
   *  provenance in the datalist option (e.g. "bước 9 · từ An Khánh (aggregate)"). The
   *  native <option label> attribute is the tooltip/secondary text in the dropdown.
   *  Value stays the column name (round-trip-safe). Backward-compatible: absent = no label. */
  suggestionLabels?: Record<string, string>;
}) {
  const listId = useId();
  const intl = useIntl();
  const field = (
    <>
      <input
        className={INPUT_CLS}
        data-testid={testid}
        list={listId}
        value={value}
        placeholder={placeholder ?? intl.formatMessage({ id: 'team_creation.intake.opChain.columnPlaceholder', defaultMessage: 'Chọn hoặc gõ tên cột' })}
        onChange={(e) => onChange(e.target.value)}
        autoComplete="off"
      />
      <datalist id={listId} data-testid={`${testid}-list`}>
        {suggestions.map((c) => {
          const lbl = suggestionLabels?.[c];
          return lbl
            ? <option key={c} value={c} label={lbl} />
            : <option key={c} value={c} />;
        })}
      </datalist>
    </>
  );
  return (
    <div className="flex flex-col gap-1">
      {labelId ? (
        <label className="flex flex-col gap-1">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
            <FormattedMessage id={labelId} defaultMessage={labelDefault ?? labelId} values={labelValues} />
          </span>
          {field}
        </label>
      ) : field}
      {suggestions.length === 0 && onUploadHint && (
        <button
          type="button"
          className="self-start text-[11px] text-accent underline-offset-2 hover:underline"
          data-testid={`${testid}-upload-cta`}
          onClick={onUploadHint}
        >
          <FormattedMessage
            id="team_creation.intake.opChain.uploadCta"
            defaultMessage="Tải tệp mẫu để lấy danh sách cột"
          />
        </button>
      )}
    </div>
  );
}

// ── R-5 / P4 org line: Tổ(role) · Phòng(category) — NO fabricated employee name ──
// teams-wizard-coherence P4: pre-build NO agent exists, so the line shows the Tổ/VAI TRÒ
// (the role category), never a fake persona NAME. The Tổ label is resolved by ONE SoT —
// `archetypeGroupLabel` (the SAME fn the Đề xuất agent badge uses) — so the Tổ reads
// IDENTICALLY across Phân tích / Đề xuất / Đặc tả. The level WORDS (Tổ/Phòng) come from
// i18n (agent_org.level.*). The Phòng VALUE keeps the editable /archetypes label (R-7);
// it is not shown elsewhere so it has no cross-step consistency constraint. When the
// archetype can't be resolved (a truly-unknown op), the line renders nothing (the card
// header still shows the op badge) — never a guessed name.
export function OrgLine({
  org, displayName, testid,
}: {
  org: StepOrg;
  /** archetype id → display_name (from GET /archetypes); the archetypeGroupLabel fallback. */
  displayName?: Map<string, string>;
  testid: string;
}) {
  const intl = useIntl();
  const team = intl.formatMessage({ id: 'agent_org.level.team', defaultMessage: 'Tổ' });
  const department = intl.formatMessage({ id: 'agent_org.level.department', defaultMessage: 'Phòng' });
  // ONE SoT for the Tổ label — identical to the Đề xuất badge (archetypeGroupLabel).
  const role = org.archetype ? archetypeGroupLabel(org.archetype, intl, displayName) : '';
  if (!role) return null;
  const phong = org.categoryLabel || org.category || '';
  const text = phong
    ? intl.formatMessage(
        { id: 'team_creation.intake.step.orglineRole', defaultMessage: '{team} {role} · {department} {category}' },
        { team, role, department, category: phong },
      )
    : intl.formatMessage(
        { id: 'team_creation.intake.step.orgRoleOnly', defaultMessage: '{team} {role}' },
        { team, role },
      );
  return (
    <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground" data-testid={testid}>
      <Users className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}

// ── lineage hint: "← từ Phân tích" (teams-wizard-coherence P4) ────────────────
// An agent op whose `provenance.intake_idx` links it back to the Phân tích op-chain shows
// a small lineage hint so the user SEES the continuity (op Phân tích → agent op + lineage).
// entry_mode 'intake' → the numbered intake step; 'analysis' → the classic analysis lane
// (no per-step index). Rendered through the shared OpChainEditorCore renderOpLead slot the
// AgentOpChainContainer fills — NOT a fork of the core. The ← arrow is an aria-hidden icon
// (the text "từ bước N (Phân tích)" carries the meaning for screen readers).
export function LineageHint({
  provenance, testid,
}: {
  provenance?: { intake_idx?: number; entry_mode?: string };
  testid: string;
}) {
  const idx = provenance?.intake_idx;
  if (idx == null) return null; // no lineage back-pointer → render nothing
  const isAnalysis = provenance?.entry_mode === 'analysis';
  return (
    <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground" data-testid={testid}>
      <ArrowLeft className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <span>
        {isAnalysis ? (
          <FormattedMessage id="team_creation.opChain.lineage.analysis" defaultMessage="từ phân tích" />
        ) : (
          <FormattedMessage
            id="team_creation.opChain.lineage.intake"
            defaultMessage="từ bước {step} (Phân tích)"
            values={{ step: idx + 1 }}
          />
        )}
      </span>
    </span>
  );
}

// ── R-3 soft-warn: a typed column the dry-run proved does not exist ───────────
export function MissingColumnWarn({ columns, testid }: { columns: string[]; testid: string }) {
  if (columns.length === 0) return null;
  return (
    <p className="flex items-start gap-1.5 text-[11px] text-status-warn-text" role="alert" data-testid={testid}>
      <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <span>
        <FormattedMessage
          id="team_creation.intake.opChain.missingColumns"
          defaultMessage="Cột không có trong dữ liệu mẫu: {cols}. Kiểm tra lại tên cột."
          values={{ cols: columns.join(', ') }}
        />
      </span>
    </p>
  );
}
