/**
 * Is there a figure on screen for a tag to label (look-2 handoff, Request 3)? A tag, a speech bubble or the LED card
 * belongs to a head the visitor can see. When the head is past the edge of the stage, or under the floating UI (the
 * rail, the header band, the timeline, a panel), the layout would still clamp the card inside the stage and nudge it
 * out of the UI, and it floated there with nobody under it ("An Xuất Dữ Liệu · bản 1/2" against the rail on the
 * overview), or a bubble sat at the edge with its tail on the border. So the projector hides it instead. Pure.
 */
import type { Rect } from "./nameplateLayout";

/**
 * A head this close to the floating UI (px) counts as under it (final-look review: "the left rail overlaps a name label on
 * the overview": a head just right of the rail, half the figure under it, had its tag pushed along the rail's edge). The
 * same margin the cameras keep a subject's head inside the safe area by (cameraShots TAG_SIDE_PX), so a framed subject keeps its tag.
 */
export const HEAD_CLEAR_PX = 12;

/** The head's projected centre, in stage px, inside the stage and HEAD_CLEAR_PX clear of every rect of the floating UI. */
export function headOnStage(x: number, y: number, size: { width: number; height: number }, chrome: readonly Rect[]): boolean {
  if (!(x >= 0 && x <= size.width && y >= 0 && y <= size.height)) return false;
  const m = HEAD_CLEAR_PX;
  for (const c of chrome) if (x >= c.l - m && x <= c.r + m && y >= c.t - m && y <= c.b + m) return false;
  return true;
}
