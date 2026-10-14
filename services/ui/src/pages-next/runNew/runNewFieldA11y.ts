/** Stable field-description wiring shared by every RunNew input renderer. */
function fieldIdPart(name: string): string {
  return name.replace(/[^A-Za-z0-9_-]/g, "-");
}

export function runFieldHintId(name: string): string {
  return `inp-${fieldIdPart(name)}-hint`;
}

export function runFieldErrorId(name: string): string {
  return `inp-${fieldIdPart(name)}-error`;
}

export function runFieldDescribedBy(name: string, invalid: boolean): string {
  return invalid
    ? `${runFieldHintId(name)} ${runFieldErrorId(name)}`
    : runFieldHintId(name);
}
