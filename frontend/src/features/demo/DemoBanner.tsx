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

  const onSwitch = () =>
    switchUser.mutate(undefined, {
      onSuccess: (me) => {
        const role = me.memberships.find((m) => m.workspace_id === workspace.id)?.role
        navigate(workspacePath(workspace.id, role === 'driver' ? 'my-route' : 'overview'), { replace: true })
      },
      onError: (error) => toast.error(errorMessage(error)),
    })

  return (
    <section aria-label="Demo" className="bg-muted sticky top-14 z-30 border-b px-4 py-2 text-sm">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-x-4 gap-y-1">
        {asDriver ? (
          <p>
            Viewing as driver ·{' '}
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
