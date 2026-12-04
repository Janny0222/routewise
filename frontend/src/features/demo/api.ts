import { useMutation, useQueryClient } from '@tanstack/react-query'
import { meQueryKey } from '@/features/auth/queries'
import { workspaceKeys } from '@/features/workspaces/queries'
import { api } from '@/lib/api/client'
import { ApiError } from '@/lib/api/errors'
import type { DemoStart, Me } from '@/lib/api/types'
import { useUiStore } from '@/stores/ui'

/** Timings for waking the free-tier backend. Mutable so tests can shorten them. */
export const demoTimings = {
  /** Between health checks while the server cold-starts. */
  pollMs: 3_000,
  /** Give up waking after this long. */
  giveUpMs: 180_000,
  /** Cap on the wait the server asks for while the demo company is being built. */
  maxPreparingWaitMs: 10_000,
  /** Stop waiting for the demo company after this long (a build takes a minute or two). */
  preparingGiveUpMs: 300_000,
}

export function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason)
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener(
      'abort',
      () => {
        clearTimeout(timer)
        reject(signal.reason)
      },
      { once: true },
    )
  })
}

/**
 * Resolve once `GET /demo/health` answers. The free backend sleeps when idle and the
 * proxy answers 502 until it is up, so poll every `pollMs`; give up after `giveUpMs`
 * with `ApiError('BACKEND_ASLEEP')`.
 */
export async function waitForBackend(signal?: AbortSignal, onTick?: (attempt: number) => void): Promise<void> {
  const deadline = Date.now() + demoTimings.giveUpMs
  for (let attempt = 1; ; attempt++) {
    onTick?.(attempt)
    try {
      await api.get('/demo/health', { signal, timeout: 15_000 })
      return
    } catch (error) {
      if (signal?.aborted) throw error
    }
    if (Date.now() + demoTimings.pollMs > deadline) {
      throw new ApiError(0, 'BACKEND_ASLEEP', "The demo server didn't wake up.")
    }
    await sleep(demoTimings.pollMs, signal)
  }
}

async function startDemo(): Promise<DemoStart> {
  const { data } = await api.post<DemoStart>('/demo')
  return data
}

async function switchDemoUser(): Promise<Me> {
  const { data } = await api.post<Me>('/demo/switch')
  return data
}

type Client = ReturnType<typeof useQueryClient>

/**
 * The other demo user of the same sandbox is now signed in. Everything cached is that
 * sandbox's data, so mark it stale without refetching: pages refetch when the new
 * role mounts them, and the page still on screen (an owner's reports) doesn't refetch
 * as a driver, who can't read them. Only the workspace is refetched now: its role changed.
 */
export function refreshForSwitchedUser(queryClient: Client, workspaceId: string): void {
  void queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'me', refetchType: 'none' })
  void queryClient.invalidateQueries({ queryKey: workspaceKeys.detail(workspaceId), exact: true })
}

function adopt(queryClient: Client, me: Me) {
  const ui = useUiStore.getState()
  ui.setSignedOut(false)
  ui.setDemoExpired(false)
  const next: Me = { user: me.user, memberships: me.memberships }
  queryClient.setQueryData(meQueryKey, next)
}

/** Create a sandbox and sign in as its guest owner. */
export function useStartDemo() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: startDemo,
    onSuccess: (me) => {
      adopt(queryClient, me)
      // A brand-new user: nothing cached before belongs to them.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
    },
  })
}

/** Swap between the sandbox's owner and its driver (see `refreshForSwitchedUser`). */
export function useSwitchDemoUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: switchDemoUser,
    onSuccess: (me) => {
      adopt(queryClient, me)
      const workspaceId = me.memberships[0]?.workspace_id
      if (workspaceId) refreshForSwitchedUser(queryClient, workspaceId)
    },
  })
}
