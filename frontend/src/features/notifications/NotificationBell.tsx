import { Bell } from 'lucide-react'
import { useNavigate } from 'react-router'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { workspacePath } from '@/layouts/nav-items'
import { cn } from '@/lib/utils'
import { useMarkAllRead, useMarkRead, useNotifications } from './api'
import { notificationText, relativeTime } from './copy'

/** Top-bar bell: unread count, latest notifications, mark one or all read. */
export function NotificationBell({ workspaceId }: { workspaceId: string }) {
  const navigate = useNavigate()
  const list = useNotifications(workspaceId)
  const markRead = useMarkRead(workspaceId)
  const markAll = useMarkAllRead(workspaceId)
  const items = list.data?.items ?? []
  const unread = list.data?.unread_count ?? 0

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label={`Notifications, ${unread} unread`}>
          <Bell aria-hidden="true" />
          {unread > 0 && (
            <span
              aria-hidden="true"
              className="bg-foreground text-background ring-card absolute -top-0.5 -right-0.5 grid h-4 min-w-4 ring-2 place-items-center rounded-full px-1 font-mono text-[10px] leading-none font-bold"
            >
              {unread > 9 ? '9+' : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80 p-0">
        <div className="flex items-center justify-between px-3 py-2">
          <DropdownMenuLabel className="p-0 text-sm font-semibold">Notifications</DropdownMenuLabel>
          {unread > 0 && (
            <DropdownMenuItem
              className="text-brand h-auto px-2 py-1 text-xs font-semibold"
              onSelect={(event) => {
                event.preventDefault()
                markAll.mutate()
              }}
            >
              Mark all read
            </DropdownMenuItem>
          )}
        </div>
        <DropdownMenuSeparator className="m-0" />
        {items.length === 0 ? (
          <p className="text-muted-foreground px-3 py-8 text-center text-sm">You’re all caught up.</p>
        ) : (
          <div className="max-h-96 overflow-y-auto py-1">
            {items.map((item) => {
              const text = notificationText(item)
              const isUnread = item.read_at === null
              return (
                <DropdownMenuItem
                  key={item.id}
                  className="flex items-start gap-3 px-3 py-2.5"
                  onSelect={() => {
                    if (isUnread) markRead.mutate(item.id)
                    void navigate(workspacePath(workspaceId, text.to))
                  }}
                >
                  <span
                    aria-hidden="true"
                    className={cn('mt-1.5 size-2 shrink-0 rounded-full', isUnread ? 'bg-brand' : 'bg-transparent')}
                  />
                  <span className="grid min-w-0 gap-0.5">
                    <span className={cn('truncate text-sm', isUnread ? 'font-semibold' : 'font-medium')}>
                      {text.title}
                    </span>
                    <span className="text-muted-foreground text-xs">{text.body}</span>
                    <span className="text-muted-foreground text-[11px]">{relativeTime(item.created_at)}</span>
                  </span>
                </DropdownMenuItem>
              )
            })}
          </div>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
