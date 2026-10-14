import type { CSSProperties } from 'react';
import { getSmoothStepPath, type EdgeProps } from '@xyflow/react';

export interface NeonFlowEdgeData {
  /** Chuỗi var(--...) lấy từ token, KHÔNG hardcode màu. */
  color?: string;
  /** Cạnh thuộc "active frontier" (data đang chảy) -> hiện particle. */
  active?: boolean;
}

/* Custom edge — animation bằng CSS (xem neon-flow.css), không SMIL nên
   không restart/nháy khi React re-render lúc status cập nhật. */
export function NeonFlowEdge({
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
}: EdgeProps) {
  const [edgePath] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });
  const d = data as NeonFlowEdgeData | undefined;
  const color = d?.color ?? 'var(--line-soft)';

  return (
    <>
      <path className="neon-edge-base" d={edgePath} />
      {d?.active ? (
        <>
          <path
            className="neon-edge-stream"
            d={edgePath}
            style={{ ['--edge-c']: color } as CSSProperties}
          />
          <path className="neon-edge-dot" d={edgePath} pathLength={100} />
        </>
      ) : null}
    </>
  );
}
