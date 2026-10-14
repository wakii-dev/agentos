/**
 * Generate a deterministic pastel color from a string (agent name).
 * Used for avatar backgrounds to give each "employee" a unique identity.
 */
export function avatarColor(name: string): string {
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash);
  }
  const h = Math.abs(hash) % 360;
  return `hsl(${h}, 55%, 65%)`;
}

/**
 * Get initials from a name (max 2 chars).
 * "An Fetch CQT" → "AF", "Transform" → "Tr"
 */
export function initials(name: string): string {
  const parts = name.replace(/^An\s+/i, 'An ').split(/[\s_-]+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return name.slice(0, 2).toUpperCase();
}
