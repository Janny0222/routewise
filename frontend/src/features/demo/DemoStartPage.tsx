import { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/queries'
import { useApplyTheme } from '@/hooks/use-theme'
import { workspacePath } from '@/layouts/nav-items'
import { errorMessage, isApiError } from '@/lib/api/errors'
import { demoTimings, sleep, useStartDemo, waitForBackend } from './api'

type Phase =
  | { kind: 'waking' }
  | { kind: 'preparing' }
  | { kind: 'busy' }
  | { kind: 'unavailable' }
  | { kind: 'asleep' }
  | { kind: 'error'; message: string }

const copy: Record<Exclude<Phase['kind'], 'error'>, { title: string; detail: string }> = {
  waking: {
    title: 'Waking the demo server…',
    detail: 'The free server sleeps when nobody is using it. This can take up to a minute.',
  },
  preparing: {
    title: 'Preparing the demo company…',
    detail: 'The real optimizer is planning MetroSwift’s sample week. This can take a minute or two.',
  },
  busy: {
    title: 'The demo is busy right now. Try again in a few minutes.',
    detail: 'Many visitors started a demo in the last hour, and this free server takes a limited number.',
  },
  unavailable: {
    title: 'The demo is temporarily unavailable.',
    detail: "The demo company couldn't be prepared. Try again later.",
  },
  asleep: {
    title: "The demo server didn't wake up.",
    detail: 'It may be restarting. Try again in a minute.',
  },
}

/**
 * `/demo`: one click from a portfolio link to a private MetroSwift sandbox.
 * Wakes the backend, creates the sandbox (once, even under StrictMode), signs in as
 * its guest owner and opens the overview.
 */
export function DemoStartPage() {
  useApplyTheme()
  const me = useMe()
  const navigate = useNavigate()
  const start = useStartDemo()
  const startDemo = start.mutateAsync
  const [phase, setPhase] = useState<Phase>({ kind: 'waking' })
  const started = useRef(false)
  const alive = useRef(true)

  const run = useCallback(async () => {
    setPhase({ kind: 'waking' })
    try {
      await waitForBackend()
      const giveUpAt = Date.now() + demoTimings.preparingGiveUpMs
      for (;;) {
        try {
          const created = await startDemo()
          if (alive.current) navigate(workspacePath(created.workspace_id, 'overview'), { replace: true })
          return
        } catch (error) {
          if (!isApiError(error) || error.code !== 'DEMO_PREPARING') throw error
          if (Date.now() >= giveUpAt) {
            if (alive.current) setPhase({ kind: 'unavailable' })
            return
          }
          if (alive.current) setPhase({ kind: 'preparing' })
          const askedMs = Number(error.details.retry_after_s ?? 10) * 1000
          await sleep(Math.min(askedMs, demoTimings.maxPreparingWaitMs))
        }
      }
    } catch (error) {
      if (!alive.current) return
      if (isApiError(error) && error.code === 'DEMO_BUSY') setPhase({ kind: 'busy' })
      else if (isApiError(error) && error.code === 'BACKEND_ASLEEP') setPhase({ kind: 'asleep' })
      else setPhase({ kind: 'error', message: errorMessage(error) })
    }
  }, [navigate, startDemo])

  const guestMembership = me.data?.user.is_guest ? me.data.memberships[0] : undefined
  const guestWorkspace = guestMembership?.workspace_id

  useEffect(() => {
    alive.current = true
    // StrictMode mounts twice: the ref keeps it to one sandbox per visit.
    if (!me.isPending && !guestWorkspace && !started.current) {
      started.current = true
      void run()
    }
    return () => {
      alive.current = false
    }
  }, [me.isPending, guestWorkspace, run])

  // Already in a live sandbox (the portfolio link clicked twice): reopen it, as whoever
  // the visitor last switched to.
  if (guestWorkspace && start.isIdle) {
    const page = guestMembership?.role === 'driver' ? 'my-route' : 'overview'
    return <Navigate to={workspacePath(guestWorkspace, page)} replace />
  }

  const text =
    phase.kind === 'error' ? { title: "Couldn't start the demo.", detail: phase.message } : copy[phase.kind]
  const failed = ['busy', 'asleep', 'unavailable', 'error'].includes(phase.kind)

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 px-4 py-10">
      <Logo />
      <div aria-live="polite">
        <h1 className="text-2xl font-bold tracking-tight">{text.title}</h1>
        <p className="text-muted-foreground mt-2 text-sm">{text.detail}</p>
      </div>
      {failed ? (
        <Button className="h-11" onClick={() => void run()}>
          Retry
        </Button>
      ) : (
        <progress aria-label="Starting the demo" className="accent-primary h-1.5 w-full" />
      )}
      <p className="text-muted-foreground text-xs">
        You get a private copy of MetroSwift Logistics, a sample company, for 7 days. No sign-up.
      </p>
    </main>
  )
}
