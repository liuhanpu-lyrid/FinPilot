export type RuleFormInput = {
  merchant_pattern: string
  category_id: string
  priority: string
}

export type RuleFormValues = {
  merchant_pattern: string
  category_id: string
  priority: number
}

export function validateRuleForm(input: RuleFormInput): RuleFormValues {
  const merchantPattern = input.merchant_pattern.trim()
  if (!merchantPattern) {
    throw new Error('Keyword is required')
  }
  if (merchantPattern.length > 120) {
    throw new Error('Keyword must be 120 characters or fewer')
  }
  if (!input.category_id) {
    throw new Error('Choose a category')
  }
  const priorityText = input.priority.trim()
  if (!/^-?\d+$/.test(priorityText)) {
    throw new Error('Priority must be a whole number')
  }
  const priority = Number(priorityText)
  if (!Number.isSafeInteger(priority)) {
    throw new Error('Priority must be a whole number')
  }
  return {
    merchant_pattern: merchantPattern,
    category_id: input.category_id,
    priority,
  }
}
