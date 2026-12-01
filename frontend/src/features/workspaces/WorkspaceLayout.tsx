import { useEffect } from 'react'
import { Link, Outlet, useParams } from 'react-router'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useMe } from '@/features/auth/queries'
import { useApplyTheme } from '@/hooks/use-theme'
import { errorMessage, isApiError } from '@/lib/api/errors'
import { AppShell } from '@/layouts/AppShell'
import { workspacePath } from '@/layouts/nav-items'
import { useUiStore } from '@/stores/ui'
import { CurrentWorkspaceContext } from './context'
import { useWorkspace } from './queries'

/** `/w/:workspaceId/*`: loads the workspace (membership-checked by the API) and frames the app. */
export function WorkspaceLayout() {
  const { workspaceId = '' } = useParams()
  const workspace = useWorkspace(workspaceId)
  const setLastWorkspaceId = useUiStore((s) => s.setLastWorkspaceId)

  useEffect(() => {
    if (workspace.data) setLastWorkspaceId(workspace.data.id)
  }, [workspace.data, setLastWorkspaceId])

  if (workspace.isPending) return <ShellSkeleton />
  if (workspace.isError) {
    const notFound = isApiError(workspace.error) && workspace.error.status === 404
    return notFound ? (
      <WorkspaceUnavailable currentId={workspaceId} />
    ) : (
      <LoadError message={errorMessage(workspace.error)} onRetry={() => workspace.refetch()} />
    )
  }

  return (
    <CurrentWorkspaceContext.Provider value={workspace.data}>
      <AppShell workspace={workspace.data}>
        <Outlet />
      </AppShell>
    </CurrentWorkspaceContext.Provider>
  )
}

function ShellSkeleton() {
  useApplyTheme()
  return (
    <output aria-label="Loading workspace" className="block min-h-dvh">
      <div className="flex h-14 items-center gap-3 border-b px-4">
        <Skeleton className="size-7" />
        <Skeleton className="h-8 w-40" />
      </div>
      <div className="mx-auto grid max-w-[1440px] gap-4 p-4 pt-6 md:grid-cols-3">
        <Skeleton className="h-40 md:col-span-2" />
        <Skeleton className="h-40" />
      </div>
    </output>
  )
}

function CenteredPanel({ children }: { children: React.ReactNode }) {
  useApplyTheme()
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 px-4 py-10">
      <Logo />
      {children}
    </main>
  )
}

function WorkspaceUnavailable({ currentId }: { currentId: string }) {
  const me = useMe()
  const others = (me.data?.memberships ?? []).filter((m) => m.workspace_id !== currentId)
  return (
    <CenteredPanel>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">This workspace isn't available</h1>
        <p className="text-muted-foreground mt-2 text-sm">
          It may have been deleted, or you're no longer a member. Ask a workspace admin to invite you
          again, or open another workspace.
        </p>
      </div>
      <ul className="grid gap-2">
        {others.map((m) => (
          <li key={m.workspace_id}>
            <Button asChild variant="outline" className="h-11 w-full justify-start">
              <Link to={workspacePath(m.workspace_id)}>Open {m.workspace_name}</Link>
            </Button>
          </li>
        ))}
        <li>
          <Button asChild className="h-11 w-full">
            <Link to="/onboarding">Create a workspace</Link>
          </Button>
        </li>
      </ul>
    </CenteredPanel>
  )
}

function LoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <CenteredPanel>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Couldn't load this workspace</h1>
        <p className="text-muted-foreground mt-2 text-sm">{message}</p>
      </div>
      <Button onClick={onRetry} className="h-11">
        Try again
      </Button>
    </CenteredPanel>
  )
}
