import { useEffect, useSyncExternalStore } from 'react'
import { useUiStore } from '@/stores/ui'

const query = '(prefers-color-scheme: dark)'

function subscribe(callback: () => void) {
  const mql = window.matchMedia(query)
  mql.addEventListener('change', callback)
  return () => mql.removeEventListener('change', callback)
}

const systemPrefersDark = () => window.matchMedia(query).matches

/** The theme actually shown ('light' | 'dark'), following the OS when set to system. */
export function useResolvedTheme(): 'light' | 'dark' {
  const preference = useUiStore((s) => s.theme)
  const systemDark = useSyncExternalStore(subscribe, systemPrefersDark, () => false)
  return preference === 'system' ? (systemDark ? 'dark' : 'light') : preference
}

/** Keep `<html class="dark">` in sync with the preference. Mount once near the root. */
export function useApplyTheme(): void {
  const resolved = useResolvedTheme()
  useEffect(() => {
    document.documentElement.classList.toggle('dark', resolved === 'dark')
  }, [resolved])
}
