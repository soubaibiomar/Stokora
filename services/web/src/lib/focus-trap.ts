/**
 * Element that must receive focus when Tab is pressed inside a modal, or null to let the browser move focus.
 * Focus outside the listed elements (the panel itself, or the page behind it) is always brought back inside.
 */
export function trapTarget<T>(focusable: T[], active: T | null, backwards: boolean): T | null {
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const inside = active !== null && focusable.includes(active);
  if (backwards) return !inside || active === first ? last : null;
  return !inside || active === last ? first : null;
}
