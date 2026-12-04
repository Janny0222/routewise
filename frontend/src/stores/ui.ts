import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

export type ThemePreference = 'light' | 'dark' | 'system'

type UiState = {
  theme: ThemePreference
  lastWorkspaceId: string | null
  commandOpen: boolean
  /** True right after the user signs out on purpose (not persisted). */
  signedOut: boolean
  /** The session that just ended was a demo guest's (not persisted). */
  demoExpired: boolean
  setTheme: (theme: ThemePreference) => void
  setLastWorkspaceId: (id: string | null) => void
  setCommandOpen: (open: boolean) => void
  setSignedOut: (value: boolean) => void
  setDemoExpired: (value: boolean) => void
}

/** Per-browser conveniences only. Nothing here is a source of truth for data. */
const safeStorage = createJSONStorage(() => {
  try {
    return localStorage
  } catch {
    // Private mode / blocked storage: fall back to an in-memory no-op.
    return { getItem: () => null, setItem: () => {}, removeItem: () => {} }
  }
})

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      theme: 'system',
      lastWorkspaceId: null,
      commandOpen: false,
      signedOut: false,
      demoExpired: false,
      setTheme: (theme) => set({ theme }),
      setLastWorkspaceId: (lastWorkspaceId) => set({ lastWorkspaceId }),
      setCommandOpen: (commandOpen) => set({ commandOpen }),
      setSignedOut: (signedOut) => set({ signedOut }),
      setDemoExpired: (demoExpired) => set({ demoExpired }),
    }),
    {
      name: 'routewise-ui',
      storage: safeStorage,
      partialize: (s) => ({ theme: s.theme, lastWorkspaceId: s.lastWorkspaceId }),
    },
  ),
)
