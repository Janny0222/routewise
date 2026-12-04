import { useLayoutEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { workspacePath } from '@/layouts/nav-items'
import { errorMessage } from '@/lib/api/errors'
import type { Workspace } from '@/lib/api/types'
import { useSwitchDemoUser } from './api'

function resetDate(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone }).format(new Date(iso))
}

/** Sticky strip on demo sandboxes: says it's sample data, and swaps owner and driver. */
export function DemoBanner({ workspace, expiresAt }: { workspace: Workspace; expiresAt: string }) {
  const navigate = useNavigate()
  const switchUser = useSwitchDemoUser()
  const asDriver = workspace.role === 'driver'
  const ref = useRef<HTMLElement>(null)

  // Full-height pages (the planner) are fixed under the top bar; they read this to
  // start below the banner too. The banner can wrap on phones, so measure it.
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const root = document.documentElement
    const update = () => root.style.setProperty('--demo-banner-h', `${el.offsetHeight}px`)
    update()
    const observer = new ResizeObserver(update)
    observer.observe(el)
    return () => {
      observer.disconnect()
      root.style.removeProperty('--demo-banner-h')
    }
  }, [])

  const onSwitch = () =>
    switchUser.mutate(undefined, {
      onSuccess: (me) => {
        const role = me.memberships.find((m) => m.workspace_id === workspace.id)?.role
        navigate(workspacePath(workspace.id, role === 'driver' ? 'my-route' : 'overview'), { replace: true })
      },
      onError: (error) => toast.error(errorMessage(error)),
    })

  return (
    <section ref={ref} aria-label="Demo" className="bg-muted sticky top-14 z-30 border-b px-4 py-2 text-sm">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-x-4 gap-y-1">
        {asDriver ? (
          <p>
            Viewing as driver · MetroSwift is a sample company. ·{' '}
            <Button variant="link" className="h-auto p-0" disabled={switchUser.isPending} onClick={onSwitch}>
              Switch back
            </Button>
          </p>
        ) : (
          <>
            <p>{`Demo workspace: MetroSwift is a sample company. Resets ${resetDate(expiresAt, workspace.timezone)}.`}</p>
            <Button size="sm" variant="outline" disabled={switchUser.isPending} onClick={onSwitch}>
              Switch to driver
            </Button>
          </>
        )}
      </div>
    </section>
  )
}
