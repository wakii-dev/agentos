// useSlotSamples — shared hook for per-slot sample column detection + deletion.
// TD-0002: DRY the 4 near-identical "call API → getIntake → setState" blocks that
// lived in IntakeOpChainContainer (detect+delete) and UploadSourceConfig (handle+delete).
//
// TD-0004: POST/DELETE now return the merged `slot` inline, so this hook reads the slot
// from the response directly — no extra GET /intake round-trip. The ONLY GET /intake
// call happens once on mount (to restore persisted slot state on re-open).
//
// Optional `onChange` lets a caller observe every applied slot (detect/remove/restore)
// without watching state via an effect — a lifted-state notification a container can use
// to keep a cross-slot aggregate in sync (see IntakeOpChainContainer). Kept generic: the
// hook has no knowledge of what the caller does with the notification.
import { useCallback, useEffect, useState } from 'react';
import { useIntl } from 'react-intl';
import { api } from '@/lib/api';
import type { SlotData, SourceSample } from '@/lib/api';
import type { WorkbookSheet } from '@/lib/api/intakeTypes';
import { formatApiError } from '@/lib/api-errors';

/** One file in a slot's files[] array. */
export interface SlotFile {
  filename: string;
  columns: string[];
  /** spec excel-multi-sheet-selection R-1/R-4: workbook sheets + the sheet columns came from. */
  sheets?: WorkbookSheet[];
  sheet_used?: string | null;
  sheets_used?: string[];
}

/**
 * True when a POST/DELETE sample-columns response carries a well-formed inline slot
 * (TD-0004 shape: `{__slot__, files: [...], columns: [...]}`).
 *
 * TD-0002: this is the ONE check every "did the response give me a usable slot?"
 * call site shares — `useSlotSamples` (below) and `IntakeOpChainContainer`'s
 * multi-source column map (which needs its OWN `Record<slotId, SampleColumnsResponse>`
 * state to feed cross-op column suggestions, so it cannot simply delegate to this hook
 * for a single slot — but it reuses this exact predicate instead of re-deriving it).
 */
export function isValidSlot(slot: SlotData | null | undefined): slot is SlotData & { files: SlotFile[] } {
  return !!slot && Array.isArray(slot.files);
}

/** Return value of `useSlotSamples`. */
export interface UseSlotSamplesResult {
  /** The union of all columns across all files in this slot. */
  columns: string[];
  /** The individual files uploaded to this slot. */
  files: SlotFile[];
  /** Last error from detect/delete, or null. */
  error: string | null;
  /** Upload a file to this slot and detect its columns. */
  detect: (file: File, inputName?: string) => Promise<void>;
  /** Remove one file from this slot by filename. */
  remove: (filename: string) => Promise<void>;
  /** R-2: pick which sheet of an uploaded workbook the columns come from (no re-upload). */
  chooseSheet: (sheets: string[], filename?: string) => Promise<void>;
  /** True while a sheet choice is being applied. */
  sheetBusy: boolean;
}

/**
 * Manage the sample files + detected columns for ONE slot.
 *
 * On mount: restores from GET /intake (persisted state) — UNLESS `initialSlot` is
 * given, in which case that seeds the state directly and the mount GET is skipped
 * (the caller already has the persisted slot from a higher-level restore, e.g.
 * `IntakeOpChainContainer`'s `sampleColumns` prop — avoids an N+1 GET /intake, one
 * per rendered op, on top of the one the parent already made).
 * On detect/remove: reads the updated slot from the POST/DELETE response inline
 * (TD-0004 — no second GET round-trip).
 *
 * @param sessionId - The active team-creation session id.
 * @param slotId - The stable slot key (e.g. `intake:sourceName` or `agent:id:op:id`).
 * @param initialSlot - Optional pre-fetched slot data to seed state without a GET.
 * @param onChange - Optional callback fired with the normalized slot (or null when
 *   cleared) every time a slot is applied (detect/remove/mount-restore). Lets a caller
 *   mirror this slot into a higher-level aggregate without a state-watching effect.
 */
export function useSlotSamples(
  sessionId: string,
  slotId: string,
  initialSlot?: SlotData | null,
  onChange?: (slot: SlotData | null) => void,
  onPersistedChange?: (samples?: Record<string, SourceSample>) => Promise<void>,
): UseSlotSamplesResult {
  const intl = useIntl();
  const [columns, setColumns] = useState<string[]>(
    isValidSlot(initialSlot) ? (initialSlot.columns ?? []) : [],
  );
  const [files, setFiles] = useState<SlotFile[]>(
    isValidSlot(initialSlot) ? (initialSlot.files as SlotFile[]) : [],
  );
  const [error, setError] = useState<string | null>(null);
  const [sheetBusy, setSheetBusy] = useState(false);

  // ── apply slot from response (shared by mount-restore + detect/remove) ──
  const applySlot = useCallback((slot: SlotData | null | undefined) => {
    if (isValidSlot(slot)) {
      const nextFiles = slot.files as SlotFile[];
      const nextCols = slot.columns ?? [];
      setFiles(nextFiles);
      setColumns(nextCols);
      // Normalize `__slot__` (the response always carries it, but keep the contract
      // explicit for the caller's aggregate keying) and notify.
      onChange?.({ __slot__: slotId, files: nextFiles, columns: nextCols, sheets: slot.sheets });
    } else {
      // Slot removed or not present
      setFiles([]);
      setColumns([]);
      onChange?.(null);
    }
  }, [onChange, slotId]);

  // ── restore on mount ──
  // One GET /intake to restore persisted slot state (re-open scenario) — skipped when
  // the caller already provided `initialSlot` (avoids a redundant round-trip).
  useEffect(() => {
    if (!sessionId || !slotId || initialSlot !== undefined) return;
    void api.getIntake(sessionId).then((r) => {
      applySlot((r.sample_columns ?? {})[slotId] as SlotData | undefined);
    }).catch(() => {
      // Graceful degrade — show uploader even if restore fails.
    });
    // `initialSlot` is intentionally excluded — it only matters for its PRESENCE
    // (undefined vs given) at mount time, not for triggering a re-fetch on change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, slotId]);

  // ── detect: upload a file → POST /intake/sample-columns ──
  const detect = useCallback(async (file: File, inputName = '') => {
    setError(null);
    try {
      const res = await api.intakeSampleColumns(sessionId, file, slotId, inputName);
      // TD-0004: use `res.slot` directly — no extra GET /intake.
      applySlot(res.slot);
      await onPersistedChange?.(res.source_samples);
    } catch (e) {
      setError(formatApiError(e, intl, 'team_creation.intake.error.sample_failed'));
    }
  }, [sessionId, slotId, intl, applySlot, onPersistedChange]);

  // ── chooseSheet: pick which sheet of an uploaded workbook to read (R-2) ──
  // No re-upload: the server already stored every sheet's header on the session, so this
  // resolves the pick there and returns the merged slot (columns + sheet_used) inline.
  const chooseSheet = useCallback(async (sheets: string[], filename = '') => {
    setError(null);
    setSheetBusy(true);
    try {
      const res = await api.intakeChooseSampleSheet(sessionId, slotId, sheets, filename);
      applySlot(res.slot);
      await onPersistedChange?.(res.source_samples);
    } catch (e) {
      setError(formatApiError(e, intl, 'team_creation.intake.error.sample_failed'));
    } finally {
      setSheetBusy(false);
    }
  }, [sessionId, slotId, intl, applySlot, onPersistedChange]);

  // ── remove: delete one file → DELETE /intake/sample-columns ──
  const remove = useCallback(async (filename: string) => {
    setError(null);
    try {
      const res = await api.deleteSampleFile(sessionId, slotId, filename);
      // TD-0004: use `res.slot` directly — no extra GET /intake.
      applySlot(res.slot);
      await onPersistedChange?.(res.source_samples);
    } catch (e) {
      setError(formatApiError(e, intl, 'team_creation.intake.error.delete_failed'));
    }
  }, [sessionId, slotId, intl, applySlot, onPersistedChange]);

  return { columns, files, error, detect, remove, chooseSheet, sheetBusy };
}
