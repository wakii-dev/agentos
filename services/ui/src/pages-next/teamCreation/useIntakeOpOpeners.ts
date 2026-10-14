import { useCallback, useRef } from 'react';

/** Stable bridge from an op picker CTA to its uploader/group target. */
export function useIntakeOpOpeners() {
  const openers = useRef<Record<number, () => void>>({});
  const registrars = useRef<Record<number, (open?: () => void) => void>>({});
  const getRegistrar = useCallback((index: number) => {
    if (!registrars.current[index]) {
      registrars.current[index] = (open) => {
        if (open) openers.current[index] = open;
        else delete openers.current[index];
      };
    }
    return registrars.current[index];
  }, []);
  const onUploadHint = useCallback((index: number) => { openers.current[index]?.(); }, []);
  return { getRegistrar, onUploadHint };
}
