import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { Me } from '@/lib/api/types'

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } },
  })
}

type Options = {
  initialEntries?: string[]
  queryClient?: QueryClient
  /** Seed the signed-in user (or `null` for signed out) without an API call. */
  me?: Me | null
  /** Render under StrictMode at the root, as main.tsx does (effects run twice). */
  strict?: boolean
}

/** Render a route table the way the app does: Query + data router + toasts. */
export function renderRoutes(routes: RouteObject[], options: Options = {}) {
  const queryClient = options.queryClient ?? makeQueryClient()
  if (options.me !== undefined) queryClient.setQueryData(['me'], options.me)
  const router = createMemoryRouter(routes, { initialEntries: options.initialEntries ?? ['/'] })
  const user = userEvent.setup()
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <RouterProvider router={router} />
        <Toaster />
      </TooltipProvider>
    </QueryClientProvider>,
    { reactStrictMode: options.strict ?? false },
  )
  return { ...utils, router, user, queryClient }
}

export const fixtures = {
  user: {
    id: '01a21684-8f0f-76c7-8584-57d2622706c6',
    email: 'jan@example.com',
    full_name: 'Jan Dela Cruz',
    created_at: '2026-12-01T00:00:00Z',
  },
  workspace: {
    id: '01a21684-909c-7ebe-9025-937d2b8514f2',
    name: 'MetroSwift Logistics',
    slug: 'metroswift-logistics',
    timezone: 'Asia/Manila',
    currency: 'PHP',
    distance_unit: 'km',
    role: 'owner' as const,
    created_at: '2026-12-01T00:00:00Z',
  },
}

export function meWith(memberships: Me['memberships'] = []): Me {
  return { user: fixtures.user, memberships }
}
