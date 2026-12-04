import type { ReactNode } from 'react'
import { useApplyTheme } from '@/hooks/use-theme'
import { DemoBanner } from '@/features/demo/DemoBanner'
import type { Workspace } from '@/lib/api/types'
import { BottomNav } from './BottomNav'
import { CommandPalette } from './CommandPalette'
import { TopNav } from './TopNav'

export function AppShell({ workspace, children }: { workspace: Workspace; children: ReactNode }) {
  useApplyTheme()
  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="bg-primary text-primary-foreground sr-only z-50 rounded-md px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <TopNav workspace={workspace} />
      {workspace.demo_expires_at && <DemoBanner workspace={workspace} expiresAt={workspace.demo_expires_at} />}
      <main id="main" className="mx-auto w-full max-w-[1440px] px-4 pt-6 pb-24 lg:pb-10">
        {children}
      </main>
      <BottomNav workspaceId={workspace.id} role={workspace.role} />
      <CommandPalette workspaceId={workspace.id} role={workspace.role} />
    </div>
  )
}
