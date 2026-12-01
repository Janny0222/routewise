import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterAll, afterEach, beforeAll } from 'vitest'
import { useUiStore } from '@/stores/ui'
import { server } from './msw'

// Parallel jsdom workers are slow on a cold start; 1 s (the default) flakes under load
// (first test per file measured at 2.7-5.5 s on a busy dev machine).
configure({ asyncUtilTimeout: 10_000 })

// jsdom lacks these; Radix and our theme hook use them.
if (!window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList
}
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver
Element.prototype.scrollIntoView ??= () => {}
Element.prototype.hasPointerCapture ??= () => false

// Unhandled requests fail the test: every API call a test makes must be declared.
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  cleanup()
  server.resetHandlers()
  document.cookie.split(';').forEach((c) => {
    document.cookie = `${c.split('=')[0].trim()}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`
  })
  localStorage.clear()
  useUiStore.setState(useUiStore.getInitialState(), true)
  document.documentElement.classList.remove('dark')
})
afterAll(() => server.close())
