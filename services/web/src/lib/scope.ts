/**
 * Single reading of the grant lists carried by the session (`sites`, `datasets`, `products`), mirroring services/api/auth.py:
 *  - ["*"]          → every value inside the tenant: no filter is sent, the server decides;
 *  - explicit list  → those values only;
 *  - []             → deny-all.
 * "*" is a grant, never an identifier: it must not reach a query string, a selector option or a label.
 */

export type Grant = readonly string[] | null | undefined;

const WILDCARD = "*";

export function isUnrestricted(grant: Grant): boolean {
  return grant?.length === 1 && grant[0] === WILDCARD;
}

export function isDenyAll(grant: Grant): boolean {
  return !grant || grant.length === 0;
}

/** Values the principal may choose from. `known` comes from the server, already limited to the tenant. */
export function selectableValues(grant: Grant, known: readonly string[] | null | undefined): string[] {
  if (isUnrestricted(grant)) return [...(known ?? [])];
  return (grant ?? []).filter((v) => v !== WILDCARD);
}

/** Server-provided values that the grant covers (used where only published values make sense). */
export function grantedValues(grant: Grant, values: readonly string[] | null | undefined): string[] {
  const list = values ?? [];
  return isUnrestricted(grant) ? [...list] : list.filter((v) => grant?.includes(v));
}

/** Dataset to send with queries. "" means "send no dataset filter". Keeps `current` while the grant still covers it. */
export function resolveDataset(grant: Grant, current = ""): string {
  if (current && current !== WILDCARD && (isUnrestricted(grant) || grant?.includes(current))) return current;
  return selectableValues(grant, [])[0] ?? "";
}

/** Human-readable grant. The wording for "everything" and "nothing" is always explicit. */
export function describeGrant(grant: Grant, text: { all: string; none: string; item?: (value: string) => string }): string {
  if (isUnrestricted(grant)) return text.all;
  const values = selectableValues(grant, []);
  return values.length ? values.map(text.item ?? String).join(", ") : text.none;
}
