/**
 * Final expenditure of a decision modified by a human, in minor units, exactly as the API reports it.
 * Null for every other status: the API also fills the field on approval (same amount) and rejection (zero).
 */
export function modifiedExpenditureMinor(decision: {
  approval_status: string;
  final_expenditure_minor?: number | null;
}): number | null {
  return decision.approval_status === "modified" ? decision.final_expenditure_minor ?? null : null;
}
