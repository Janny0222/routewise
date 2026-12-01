/**
 * Where to go after sign-in. Only same-site paths are allowed, so a link like
 * /login?next=//evil.com can't bounce users to another site (open redirect).
 *
 * Prefix checks alone aren't enough: browsers strip tabs and newlines while parsing,
 * so "/\t/evil.com" becomes "//evil.com". We reject control characters and
 * backslashes outright, then resolve the path against our own origin and require
 * that it stays there.
 */
// oxlint-disable-next-line no-control-regex -- matching control characters is the point
const UNSAFE = /[\u0000-\u001F\u007F\\]/

export function safeNext(raw: string | null | undefined, fallback = '/'): string {
  if (!raw) return fallback
  let value: string
  try {
    value = decodeURIComponent(raw)
  } catch {
    return fallback
  }
  if (UNSAFE.test(value) || !value.startsWith('/') || value.startsWith('//')) return fallback

  const origin = window.location.origin
  let url: URL
  try {
    url = new URL(value, origin)
  } catch {
    return fallback
  }
  if (url.origin !== origin) return fallback
  return `${url.pathname}${url.search}${url.hash}`
}
