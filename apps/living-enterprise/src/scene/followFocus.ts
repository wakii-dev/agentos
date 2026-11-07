/**
 * Who the follow-workflow camera is on right now: the beat's subject. The rig writes it each frame
 * (CameraRig.tsx); the ground marker (FollowMarker.tsx) and the name tags (NameplateProjector.tsx)
 * read it, so a still frame shows who the camera is following. Null whenever the rig is not in
 * follow mode. Not a store field: it changes per frame and nothing but the scene reads it.
 */
export const followFocus: { id: string | null } = { id: null };

/** The person a follow key is about: the worker at work, the receiver of a handoff, the approver at a gate. */
export function subjectOf(key: string | null): string | null {
  const [kind, a, b] = (key ?? "").split("|");
  switch (kind) {
    case "worker":
    case "mobilize":
      return a || null;
    case "handoff":
      return b || null;
    case "approval":
      return b || a || null;
    default:
      return null;
  }
}
