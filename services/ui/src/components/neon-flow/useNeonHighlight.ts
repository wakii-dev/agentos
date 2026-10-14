import { useCallback, useMemo, useState } from 'react';
import { buildAdjacency, lineageOf } from './graph';

interface Pair {
  from: string;
  to: string;
}

export interface NeonHighlight {
  /** id node đang được soi (hover hoặc ghim), null nếu không. */
  focusId: string | null;
  /** Tập node thuộc lineage của focus, null khi không soi. */
  connected: Set<string> | null;
  pinId: string | null;
  onEnter: (id: string) => void;
  onLeave: () => void;
  togglePin: (id: string) => void;
  clearPin: () => void;
}

/** Quản lý hover/pin -> tính tập lineage để dim/focus node. */
export function useNeonHighlight(edges: ReadonlyArray<Pair>): NeonHighlight {
  const adj = useMemo(() => buildAdjacency(edges), [edges]);
  const [hoverId, setHoverId] = useState<string | null>(null);
  const [pinId, setPinId] = useState<string | null>(null);
  const focusId = pinId ?? hoverId;

  const connected = useMemo(
    () => (focusId ? lineageOf(focusId, adj) : null),
    [focusId, adj],
  );

  const onEnter = useCallback((id: string) => setHoverId(id), []);
  const onLeave = useCallback(() => setHoverId(null), []);
  const togglePin = useCallback(
    (id: string) => setPinId((p) => (p === id ? null : id)),
    [],
  );
  const clearPin = useCallback(() => setPinId(null), []);

  return { focusId, connected, pinId, onEnter, onLeave, togglePin, clearPin };
}
