// ── Trial mode picker (Package 3A.3) ────────────────────────────────────────
// Moved VERBATIM out of TeamCreation.tsx (whitespace-only re-indent). Mode A
// ('sample') runs the op-chain on the uploaded sample; Mode B ('real') runs the real
// flow end-to-end and is the publish gate. Presentational only — the selected mode
// lives in useTrialOrchestration, the mode that produced results in DraftState.
import { useRef, type Dispatch, type KeyboardEvent, type SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Check as CheckIcon } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import type { TrialMode, TrialSlice } from './draftReducer';

export interface TrialModePickerProps {
  trialMode: TrialMode;
  setTrialMode: Dispatch<SetStateAction<TrialMode>>;
  loading: boolean;
  sampleAvailable: boolean;
  trialModeGreen: TrialSlice['trialModeGreen'];
}

export function TrialModePicker({ trialMode, setTrialMode, loading, sampleAvailable, trialModeGreen }: TrialModePickerProps) {
  const intl = useIntl();
  const modes = ['sample', 'real'] as const;
  const radioRefs = useRef<Record<TrialMode, HTMLButtonElement | null>>({ sample: null, real: null });

  const selectAndFocus = (mode: TrialMode) => {
    setTrialMode(mode);
    radioRefs.current[mode]?.focus();
  };

  const handleRadioKeyDown = (event: KeyboardEvent<HTMLButtonElement>, currentMode: TrialMode) => {
    if (loading) return;
    const currentIndex = modes.indexOf(currentMode);
    let nextIndex: number | undefined;
    switch (event.key) {
      case 'ArrowLeft':
      case 'ArrowUp':
        nextIndex = (currentIndex - 1 + modes.length) % modes.length;
        break;
      case 'ArrowRight':
      case 'ArrowDown':
        nextIndex = (currentIndex + 1) % modes.length;
        break;
      case 'Home':
        nextIndex = 0;
        break;
      case 'End':
        nextIndex = modes.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    selectAndFocus(modes[nextIndex]);
  };

  return (
    <>
      {/* R-13: two trial modes. Mode A runs the op-chain on the uploaded sample
          (fast logic check, no browser fetch); Mode B runs the real flow
          end-to-end (the publish-gate check). A clear segmented toggle so the
          user knows exactly which kind of run they are starting. */}
      <fieldset className="mb-3" data-testid="trial-mode-picker">
        <legend className="text-sm font-medium mb-1.5">
          <FormattedMessage id="team_creation.trial.mode_picker.legend" />
        </legend>
        <div role="radiogroup" aria-label={intl.formatMessage({ id: 'team_creation.trial.mode_picker.legend' })} className="flex flex-col gap-2 sm:flex-row sm:gap-3">
          {modes.map((m) => {
            const selected = trialMode === m;
            return (
              <button
                key={m}
                ref={(node) => { radioRefs.current[m] = node; }}
                type="button"
                role="radio"
                aria-checked={selected}
                tabIndex={selected ? 0 : -1}
                data-testid={`trial-mode-${m}`}
                onClick={() => setTrialMode(m)}
                onKeyDown={(event) => handleRadioKeyDown(event, m)}
                disabled={loading}
                className={`flex-1 text-left rounded-lg border px-3 py-2.5 transition-colors disabled:opacity-60 ${
                  selected
                    ? 'border-accent bg-accent-soft ring-1 ring-accent'
                    : 'border-line-soft bg-paper hover:border-accent/50'
                }`}
              >
                <span className="flex items-center gap-2 text-sm font-medium text-ink">
                  {selected && <CheckIcon className="h-3.5 w-3.5 text-accent" aria-hidden="true" />}
                  <FormattedMessage id={`team_creation.trial.mode_${m}.title`} />
                  {m === 'sample' && sampleAvailable && (
                    <Badge variant="outline" className="ml-1 text-[10px] px-1.5 py-0">
                      <FormattedMessage id="team_creation.trial.mode_sample.has_data" />
                    </Badge>
                  )}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">
                  <FormattedMessage id={`team_creation.trial.mode_${m}.desc`} />
                </span>
              </button>
            );
          })}
        </div>
        {/* When the backend reports sample data, nudge the user to do Mode A
            first — the publish gate requires it before Mode B (R-13). */}
        {sampleAvailable && !trialModeGreen.sample && (
          <p data-testid="trial-mode-sample-hint" className="mt-1.5 text-xs text-muted-foreground">
            <FormattedMessage id="team_creation.trial.mode_picker.sample_first_hint" />
          </p>
        )}
      </fieldset>
    </>
  );
}
