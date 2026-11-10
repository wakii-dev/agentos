/**
 * The colour of the glass inside the office (meeting rooms, booths, partitions). Glass this thin is lit as a surface at 10–12 %
 * alpha, so a pale tint lays a milky film over everything behind it: review of the far views measured +20/255 over the room,
 * and a red LED behind it read pink. A dark tint leaves the people behind true to colour; its speculars still say "glass".
 * The curtain wall keeps its own pale tint (shell.ts), the sky behind it wants that.
 */
export const ROOM_GLASS = "#171d27";
