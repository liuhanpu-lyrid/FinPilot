export type ImportEligibility = {
  commit_eligible: boolean
  unresolved_duplicate_count: number
  unresolved_type_count: number
  invalid_selected_count: number
  invalid_rows: number
}

export function commitBlockers(summary: ImportEligibility): string[] {
  const blockers: string[] = []
  if (summary.unresolved_duplicate_count > 0) {
    blockers.push(`${summary.unresolved_duplicate_count} unresolved duplicate rows`)
  }
  if (summary.unresolved_type_count > 0) {
    blockers.push(`${summary.unresolved_type_count} unresolved transaction types`)
  }
  if (summary.invalid_selected_count > 0) {
    blockers.push(`${summary.invalid_selected_count} invalid rows are still selected`)
  }
  if (!summary.commit_eligible && blockers.length === 0) {
    blockers.push('The batch is not ready to commit')
  }
  return blockers
}
