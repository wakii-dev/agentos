import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';

type Density = 'compact' | 'normal' | 'loose';

interface PrefsCtx {
  density: Density;
  reduceMotion: boolean;
  setDensity: (d: Density) => void;
  setReduceMotion: (b: boolean) => void;
}

const Ctx = createContext<PrefsCtx | null>(null);

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [density, setDensityState] = useState<Density>(
    () => (localStorage.getItem('aops.density') as Density) || 'normal',
  );
  const [reduceMotion, setReduceMotionState] = useState<boolean>(
    () => localStorage.getItem('aops.reduceMotion') === '1',
  );

  useEffect(() => {
    document.documentElement.setAttribute('data-density', density);
    localStorage.setItem('aops.density', density);
  }, [density]);

  useEffect(() => {
    document.documentElement.toggleAttribute('data-reduce-motion', reduceMotion);
    localStorage.setItem('aops.reduceMotion', reduceMotion ? '1' : '0');
  }, [reduceMotion]);

  const setDensity = useCallback((d: Density) => setDensityState(d), []);
  const setReduceMotion = useCallback((b: boolean) => setReduceMotionState(b), []);

  return (
    <Ctx.Provider value={{ density, reduceMotion, setDensity, setReduceMotion }}>
      {children}
    </Ctx.Provider>
  );
}

export function usePrefs(): PrefsCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('usePrefs must be used within PrefsProvider');
  return ctx;
}
