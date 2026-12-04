import { Check, ChevronsUpDown, Plus, Settings } from 'lucide-react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useMe } from '@/features/auth/queries'
import type { Workspace } from '@/lib/api/types'
import { workspacePath } from './nav-items'

export function WorkspaceBadge({ name }: { name: string }) {
  return (
    <span
      aria-hidden="true"
      className="grid size-6 shrink-0 place-items-center rounded-md bg-linear-to-br from-[#0d9488] to-[#06b6d4] text-[11px] font-bold text-white"
    >
      {name.trim().charAt(0).toUpperCase()}
    </span>
  )
}

export function WorkspaceSwitcher({ current }: { current: Workspace }) {
  const me = useMe()
  const guest = me.data?.user.is_guest === true
  const memberships = me.data?.memberships ?? []

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          className="h-9 max-w-[42vw] min-w-0 gap-2 px-2 sm:max-w-56"
          aria-label={`Workspace: ${current.name}. Switch workspace`}
        >
          <WorkspaceBadge name={current.name} />
          <span className="truncate font-semibold">{current.name}</span>
          <ChevronsUpDown aria-hidden="true" className="text-muted-foreground size-4" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuLabel className="text-muted-foreground text-xs font-medium">Workspaces</DropdownMenuLabel>
        <DropdownMenuGroup>
          {memberships.map((m) => (
            <DropdownMenuItem key={m.workspace_id} asChild>
              <Link to={workspacePath(m.workspace_id)}>
                <WorkspaceBadge name={m.workspace_name} />
                <span className="flex-1 truncate">{m.workspace_name}</span>
                {m.workspace_id === current.id && <Check aria-label="Current workspace" className="size-4" />}
              </Link>
            </DropdownMenuItem>
          ))}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link to={workspacePath(current.id, 'settings')}>
            <Settings aria-hidden="true" />
            Workspace settings
          </Link>
        </DropdownMenuItem>
        {!guest && (
          <DropdownMenuItem asChild>
            <Link to="/onboarding">
              <Plus aria-hidden="true" />
              Create workspace
            </Link>
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
