/**
 * What an automation worker has at its seat in place of a figure: its named group (`worker-<id>`, with its
 * floor, as every person has) and the pointer's hit volume, fitted to the station. The station itself is
 * drawn instanced per floor (AutomationStations.tsx); it never moves, so neither does this.
 */
import { useMemo } from "react";
import type { Worker } from "@/domain/types";
import { figureHandlers } from "../figurePointer";
import { personFloor } from "../liveAnchor";
import { geo } from "../sceneMaterials";

export function StationSeat({ worker }: { worker: Worker }) {
  const handlers = useMemo(() => figureHandlers(worker.id), [worker.id]);
  return (
    <group name={`worker-${worker.id}`} userData={{ floor: personFloor(worker).floor }}>
      <mesh visible={false} position={[0, 0.6, 0.1]} geometry={geo.box(0.5, 1.2, 0.5)} {...handlers} />
    </group>
  );
}
