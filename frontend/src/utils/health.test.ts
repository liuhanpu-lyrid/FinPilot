import { describe, expect, it } from 'vitest'

import { healthMessage } from './health.ts'

describe('healthMessage', () => {
  it('describes a successful health check', () => {
    expect(healthMessage('success', 'ok')).toBe('API is reachable')
  })

  it('describes an unavailable API', () => {
    expect(healthMessage('error')).toBe('API is unavailable')
  })

  it('describes the loading state', () => {
    expect(healthMessage('loading')).toBe('Checking API...')
  })
})
