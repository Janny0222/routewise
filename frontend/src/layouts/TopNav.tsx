import { Search } from 'lucide-react'
import { Link, NavLink } from 'react-router'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import type { Workspace } from '@/lib/api/types'
import { cn } from '@/lib/utils'
import { useUiStore } from '@/stores/ui'
import { homeSegment, navItemsFor, workspacePath } from './nav-items'
import { NotificationBell } from '@/features/notifications/NotificationBell'
import { ThemeToggle } from './ThemeToggle'
import { UserMenu } from './UserMenu'
import { WorkspaceSwitcher } from './WorkspaceSwitcher'

export function TopNav({ workspace }: { workspace: Workspace }) {
  const openCommand = useUiStore((s) => s.setCommandOpen)
  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

  return (
    <header className="bg-card/85 supports-backdrop-filter:bg-card/70 sticky top-0 z-40 border-b backdrop-blur-md">
      <div className="mx-auto flex h-14 max-w-[1440px] items-center gap-2 px-3 sm:gap-3 sm:px-4">
        <Link to={workspacePath(workspace.id, homeSegment(workspace.role))} className="rounded-md" aria-label="RouteWise home">
          <Logo showWordmark={false} className="sm:hidden" />
          <Logo className="hidden sm:inline-flex" />
        </Link>
        <WorkspaceSwitcher current={workspace} />

        <nav aria-label="Main" className="ml-2 hidden items-center gap-0.5 lg:flex">
          {navItemsFor(workspace.role).map((item) => (
            <NavLink
              key={item.segment}
              to={workspacePath(workspace.id, item.segment)}
              className={({ isActive }) =>
                cn(
                  'relative rounded-md px-3 py-2 text-sm font-semibold whitespace-nowrap transition-colors',
                  'text-muted-foreground hover:text-foreground',
                  isActive &&
                    'text-foreground after:bg-brand after:absolute after:inset-x-3 after:-bottom-[9px] after:h-0.5 after:rounded-full',
                )
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-0.5 sm:gap-1">
          <Button
            variant="outline"
            className="text-muted-foreground hidden h-9 w-52 justify-start gap-2 px-3 font-normal xl:flex"
            onClick={() => openCommand(true)}
          >
            <Search aria-hidden="true" className="size-4" />
            Search or jump to…
            <kbd className="bg-muted ml-auto rounded border px-1.5 font-mono text-[11px]">
              {isMac ? '⌘K' : 'Ctrl K'}
            </kbd>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="xl:hidden"
            aria-label="Search or jump to"
            onClick={() => openCommand(true)}
          >
            <Search aria-hidden="true" />
          </Button>
          <NotificationBell workspaceId={workspace.id} />
          <ThemeToggle />
          <UserMenu workspaceId={workspace.id} />
        </div>
      </div>
    </header>
  )
}
