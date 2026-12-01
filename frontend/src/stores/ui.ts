import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

export type ThemePreference = 'light' | 'dark' | 'system'

type UiState = {
  theme: ThemePreference
  lastWorkspaceId: string | null
  commandOpen: boolean
  /** True right after the user signs out on purpose (not persisted). */
  signedOut: boolean
  setTheme: (theme: ThemePreference) => void
  setLastWorkspaceId: (id: string | null) => void
  setCommandOpen: (open: boolean) => void
  setSignedOut: (value: boolean) => void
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
      setTheme: (theme) => set({ theme }),
      setLastWorkspaceId: (lastWorkspaceId) => set({ lastWorkspaceId }),
      setCommandOpen: (commandOpen) => set({ commandOpen }),
      setSignedOut: (signedOut) => set({ signedOut }),
    }),
    {
      name: 'routewise-ui',
      storage: safeStorage,
      partialize: (s) => ({ theme: s.theme, lastWorkspaceId: s.lastWorkspaceId }),
    },
  ),
)
