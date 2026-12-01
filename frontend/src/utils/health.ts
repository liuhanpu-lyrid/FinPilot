export function healthMessage(state: 'loading' | 'success' | 'error', status?: string): string {
  if (state === 'loading') {
    return 'Checking API...'
  }
  if (state === 'error') {
    return 'API is unavailable'
  }
  if (status === 'ok') {
    return 'API is reachable'
  }
  return 'API returned an unexpected status'
}
