import { LogOut, Moon, Plus, Settings, Sun } from 'lucide-react'
import { useEffect } from 'react'
import { useNavigate } from 'react-router'
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from '@/components/ui/command'
import { useMe } from '@/features/auth/queries'
import { useResolvedTheme } from '@/hooks/use-theme'
import { useUiStore } from '@/stores/ui'
import type { Role } from '@/lib/api/types'
import { navItemsFor, workspacePath } from './nav-items'
import { useSignOut } from './account'
import { WorkspaceBadge } from './WorkspaceSwitcher'

export function CommandPalette({ workspaceId, role }: { workspaceId: string; role: Role }) {
  const open = useUiStore((s) => s.commandOpen)
  const setOpen = useUiStore((s) => s.setCommandOpen)
  const setTheme = useUiStore((s) => s.setTheme)
  const resolved = useResolvedTheme()
  const navigate = useNavigate()
  const me = useMe()
  const guest = me.data?.user.is_guest === true
  const signOut = useSignOut()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        setOpen(!useUiStore.getState().commandOpen)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [setOpen])

  const run = (fn: () => void) => () => {
    setOpen(false)
    fn()
  }

  return (
    <CommandDialog open={open} onOpenChange={setOpen} title="Search RouteWise" description="Jump to a page or run a command.">
      <CommandInput placeholder="Search pages and commands…" />
      <CommandList>
        <CommandEmpty>Nothing matches that.</CommandEmpty>
        <CommandGroup heading="Go to">
          {navItemsFor(role).map((item) => (
            <CommandItem key={item.segment} onSelect={run(() => navigate(workspacePath(workspaceId, item.segment)))}>
              <item.icon aria-hidden="true" />
              {item.label}
            </CommandItem>
          ))}
          <CommandItem onSelect={run(() => navigate(workspacePath(workspaceId, 'settings')))}>
            <Settings aria-hidden="true" />
            Workspace settings
          </CommandItem>
        </CommandGroup>
        {(me.data?.memberships.length ?? 0) > 1 && (
          <>
            <CommandSeparator />
            <CommandGroup heading="Switch workspace">
              {me.data?.memberships
                .filter((m) => m.workspace_id !== workspaceId)
                .map((m) => (
                  <CommandItem key={m.workspace_id} onSelect={run(() => navigate(workspacePath(m.workspace_id)))}>
                    <WorkspaceBadge name={m.workspace_name} />
                    {m.workspace_name}
                  </CommandItem>
                ))}
            </CommandGroup>
          </>
        )}
        <CommandSeparator />
        <CommandGroup heading="Actions">
          {!guest && (
            <CommandItem onSelect={run(() => navigate('/onboarding'))}>
              <Plus aria-hidden="true" />
              Create workspace
            </CommandItem>
          )}
          <CommandItem onSelect={run(() => setTheme(resolved === 'dark' ? 'light' : 'dark'))}>
            {resolved === 'dark' ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
            Switch to {resolved === 'dark' ? 'light' : 'dark'} mode
          </CommandItem>
          <CommandItem onSelect={run(signOut)}>
            <LogOut aria-hidden="true" />
            Sign out
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
