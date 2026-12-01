import { describe, expect, it } from 'vitest'
import { safeNext } from './safe-redirect'

describe('safeNext', () => {
  it.each([
    ['/w/123/overview', '/w/123/overview'],
    ['/invitations/abc?x=1', '/invitations/abc?x=1'],
    ['/', '/'],
  ])('keeps same-site path %s', (input, expected) => {
    expect(safeNext(input)).toBe(expected)
  })

  it.each([
    null,
    '',
    '//evil.com',
    '/\\evil.com',
    'https://evil.com',
    'javascript:alert(1)',
    'w/123',
    '/%2F%2Fevil.com',
  ])('falls back for unsafe value %s', (input) => {
    expect(safeNext(input, '/home')).toBe('/home')
  })
})
