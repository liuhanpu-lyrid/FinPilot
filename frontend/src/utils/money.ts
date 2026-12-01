const AMOUNT_PATTERN = /^-?(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/

export function formatHkd(cents: number): string {
  if (!Number.isSafeInteger(cents)) {
    throw new Error('Amount is outside the safe integer range')
  }
  const negative = cents < 0
  const absolute = Math.abs(cents)
  const dollars = Math.floor(absolute / 100)
  const remainder = absolute % 100
  const grouped = dollars.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${negative ? '-' : ''}HK$${grouped}.${remainder.toString().padStart(2, '0')}`
}

export function centsToDecimal(cents: number): string {
  if (!Number.isSafeInteger(cents)) {
    throw new Error('Amount is outside the safe integer range')
  }
  const absolute = Math.abs(cents)
  return `${Math.floor(absolute / 100)}.${(absolute % 100).toString().padStart(2, '0')}`
}

export function decimalToCents(value: string): number {
  const text = value.trim()
  if (!AMOUNT_PATTERN.test(text)) {
    throw new Error('Enter an HKD amount with at most two decimal places')
  }
  const negative = text.startsWith('-')
  const unsigned = negative ? text.slice(1) : text
  const [wholePart, fraction = ''] = unsigned.split('.')
  const whole = wholePart === '' ? '0' : wholePart
  const cents = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  if (!Number.isSafeInteger(cents) || cents > 99_999_999_999) {
    throw new Error('Amount exceeds the supported range')
  }
  return negative ? -cents : cents
}