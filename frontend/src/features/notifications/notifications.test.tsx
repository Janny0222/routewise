import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { NotificationItem, Role } from '@/lib/api/types'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { notificationText } from './copy'

const ws = fixtures.workspace
const Probe = ({ label }: { label: string }) => <p>{label}</p>

const routes = [
  {
    path: '/w/:workspaceId',
    element: <WorkspaceLayout />,
    children: [
      { path: 'overview', element: <Probe label="Overview page" /> },
      { path: 'my-route', element: <Probe label="My route page" /> },
      { path: 'planner/:planId', element: <Probe label="Planner page" /> },
    ],
  },
]

const at = '2026-12-02T01:00:00Z'
const items: NotificationItem[] = [
  {
    id: 'n1',
    type: 'stop_failed',
    payload: { plan_id: 'p1', plan_name: 'Tuesday north', route_id: 'r1', reference: 'RP-2', reason: 'customer_absent' },
    read_at: null,
    created_at: at,
  },
  {
    id: 'n2',
    type: 'optimization_completed',
    payload: { plan_id: 'p1', plan_name: 'Tuesday north', routes: 3, unassigned: 1 },
    read_at: '2026-12-02T02:00:00Z',
    created_at: at,
  },
]

function serve(list: NotificationItem[], unread: number, role: Role = 'owner') {
  const calls: string[] = []
  let count = unread
  server.use(
    http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(`/workspaces/${ws.id}/notifications`), () =>
      HttpResponse.json({ items: list, unread_count: count }),
    ),
    http.post(apiUrl(`/workspaces/${ws.id}/notifications/:id/read`), ({ params }) => {
      calls.push(`read ${params.id as string}`)
      count = Math.max(0, count - 1)
      const item = list.find((i) => i.id === params.id)
      return HttpResponse.json({ ...item, read_at: at })
    }),
    http.post(apiUrl(`/workspaces/${ws.id}/notifications/read-all`), () => {
      calls.push('read-all')
      const updated = count
      count = 0
      return HttpResponse.json({ updated })
    }),
  )
  return calls
}

function open(role: Role = 'owner', path = 'overview') {
  return renderRoutes(routes, {
    initialEntries: [`/w/${ws.id}/${path}`],
    me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]),
  })
}

describe('notificationText', () => {
  it('words every notification type from its payload', () => {
    const base = { id: 'x', read_at: null, created_at: at }
    expect(
      notificationText({
        ...base,
        type: 'route_assigned',
        payload: { plan_id: 'p', plan_name: 'Tuesday north', route_id: 'r', vehicle_name: 'Van 1', plan_date: '2026-12-03', stops: 4 },
      }),
    ).toEqual({ title: 'New route: Van 1', body: 'Tuesday north · 4 stops · Thu, Dec 3', to: 'my-route' })
    expect(
      notificationText({
        ...base,
        type: 'route_unassigned',
        payload: { plan_id: 'p', plan_name: 'Tuesday north', vehicle_name: 'Van 1', plan_date: '2026-12-03' },
      }),
    ).toEqual({ title: 'Route removed: Van 1', body: 'Tuesday north is no longer assigned to you.', to: 'my-route' })
    expect(notificationText({ ...base, ...items[1] })).toEqual({
      title: 'Optimization finished',
      body: 'Tuesday north: 3 routes, 1 unassigned.',
      to: 'planner/p1',
    })
    expect(
      notificationText({ ...base, type: 'optimization_failed', payload: { plan_id: 'p1', plan_name: 'Big day', error_code: 'INFEASIBLE' } }),
    ).toEqual({
      title: 'Optimization failed',
      body: 'Big day: The vehicles can’t carry every delivery together.',
      to: 'planner/p1',
    })
    expect(notificationText({ ...base, ...items[0] })).toEqual({
      title: 'Delivery failed: RP-2',
      body: 'Tuesday north · Customer not available',
      to: 'planner/p1',
    })
    expect(
      notificationText({
        ...base,
        type: 'route_completed',
        payload: { plan_id: 'p1', plan_name: 'Tuesday north', route_id: 'r', vehicle_name: 'Van 1', delivered: 3, failed: 1 },
      }),
    ).toEqual({ title: 'Route completed: Van 1', body: 'Tuesday north · 3 delivered, 1 failed', to: 'planner/p1' })
  })
})

describe('NotificationBell', () => {
  it('shows the unread count', async () => {
    serve(items, 3)
    open()

    expect(await screen.findByRole('button', { name: 'Notifications, 3 unread' })).toHaveTextContent('3')
  })

  it('caps the badge at 9+', async () => {
    serve(items, 12)
    open()

    expect(await screen.findByRole('button', { name: 'Notifications, 12 unread' })).toHaveTextContent('9+')
  })

  it('lists notifications; clicking one marks it read and opens its page', async () => {
    const calls = serve(items, 1)
    const { user } = open()

    await user.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
    const menu = await screen.findByRole('menu')
    expect(within(menu).getByText('Delivery failed: RP-2')).toBeInTheDocument()
    expect(within(menu).getByText('Tuesday north: 3 routes, 1 unassigned.')).toBeInTheDocument()
    await user.click(within(menu).getByRole('menuitem', { name: /Delivery failed: RP-2/ }))

    expect(await screen.findByText('Planner page')).toBeInTheDocument()
    expect(calls).toEqual(['read n1'])
    expect(await screen.findByRole('button', { name: 'Notifications, 0 unread' })).toBeInTheDocument()
  })

  it('marks all read', async () => {
    const calls = serve(items, 1)
    const { user } = open()

    await user.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Mark all read' }))

    await waitFor(() => expect(calls).toEqual(['read-all']))
    await user.keyboard('{Escape}')
    expect(await screen.findByRole('button', { name: 'Notifications, 0 unread' })).not.toHaveTextContent(/\d/)
  })

  it('says when there is nothing new', async () => {
    serve([], 0)
    const { user } = open()

    await user.click(await screen.findByRole('button', { name: 'Notifications, 0 unread' }))

    expect(await screen.findByText('You’re all caught up.')).toBeInTheDocument()
  })

  it('is there for drivers too, leading to their route', async () => {
    serve(
      [
        {
          id: 'n9',
          type: 'route_assigned',
          payload: { plan_id: 'p', plan_name: 'Tuesday north', route_id: 'r', vehicle_name: 'Van 1', plan_date: '2026-12-03', stops: 2 },
          read_at: null,
          created_at: at,
        },
      ],
      1,
      'driver',
    )
    const { user } = open('driver', 'my-route')

    await user.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
    await user.click(await screen.findByRole('menuitem', { name: /New route: Van 1/ }))

    expect(await screen.findByText('My route page')).toBeInTheDocument()
  })
})
