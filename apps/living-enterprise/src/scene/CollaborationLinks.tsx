/**
 * How work moves between digital colleagues on the floor: work packets (packets/PacketLayer.tsx)
 * instead of the light beams (owner, 2026-11-07: "thông minh hơn là việc bắn các tia sáng"). A
 * handoff becomes a small point of light with a short fading trail that rises from the sender's
 * monitor, travels the aisles and docks into the receiver's (the sender's bubble says what it is);
 * the people encounters (encounters.ts) carry the conversation beside it.
 * A person never sends a packet. On by default; the display option `workFlow` ("Luồng công việc") turns packets
 * and traces off, and they then cost nothing. Every route a packet can take is planned in idle time
 * as soon as the roster is known, toggle on or off (the follow camera frames the packet either way).
 */
import { useEffect } from "react";
import { useStore } from "@/engine/store";
import { clearPacketDebug } from "./packets/debug";
import { PacketLayer } from "./packets/PacketLayer";
import { warmPacketRoutes } from "./packets/route";

export function CollaborationLinks({ lite }: { lite: boolean }) {
  const show = useStore((s) => s.display.workFlow);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  useEffect(() => { if (!show) clearPacketDebug(); }, [show]);
  useEffect(() => {
    let stop = false;
    void warmPacketRoutes(useStore.getState(), {}, () => stop);
    return () => { stop = true; };
  }, [workers, humans]);
  if (!show) return null;
  return <PacketLayer lite={lite} />;
}
