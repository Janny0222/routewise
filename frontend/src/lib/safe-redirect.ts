/**
 * Where to go after sign-in. Only same-site relative paths are allowed, so a link
 * like /login?next=//evil.com can't bounce users to another site (open redirect).
 */
export function safeNext(raw: string | null | undefined, fallback = '/'): string {
  if (!raw) return fallback
  let decoded: string
  try {
    decoded = decodeURIComponent(raw)
  } catch {
    return fallback
  }
  const value = decoded.trim()
  const isRelativePath = value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/\\')
  return isRelativePath ? value : fallback
}
