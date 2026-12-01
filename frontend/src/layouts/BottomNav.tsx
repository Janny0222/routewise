import { NavLink } from 'react-router'
import { cn } from '@/lib/utils'
import { navItems, workspacePath } from './nav-items'

/** Phone navigation (< 768px): the same five destinations, thumb-reachable. */
export function BottomNav({ workspaceId }: { workspaceId: string }) {
  return (
    <nav
      aria-label="Main (mobile)"
      className="bg-card/95 fixed inset-x-0 bottom-0 z-40 border-t pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden"
    >
      <ul className="grid grid-cols-5">
        {navItems.map((item) => (
          <li key={item.segment}>
            <NavLink
              to={workspacePath(workspaceId, item.segment)}
              className={({ isActive }) =>
                cn(
                  'flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px] font-semibold',
                  isActive ? 'text-primary' : 'text-muted-foreground',
                )
              }
            >
              <item.icon aria-hidden="true" className="size-5" />
              {item.short}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
