import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import { RedirectIfAuthed, RequireAuth } from '@/features/auth/RequireAuth'
import { WorkspaceIndex } from '@/features/workspaces/WorkspaceIndex'
import { WorkspaceHome } from '@/features/workspaces/pages/WorkspaceHome'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import { RootErrorBoundary, RouteLoading } from './RootErrorBoundary'

/*
 * Guards and the app shell load eagerly; every page is its own chunk (route-level
 * code splitting, spec §C). Form-heavy pages pull in zod and react-hook-form only
 * when they are opened.
 */

const page = (load: () => Promise<{ Component: React.ComponentType }>) => ({ lazy: load })

const comingSoon = (title: string, description: string, phase: string) =>
  page(async () => {
    const { ComingSoonPage } = await import('@/features/placeholders/ComingSoonPage')
    return { Component: () => <ComingSoonPage title={title} description={description} phase={phase} /> }
  })

const appRoutes: RouteObject[] = [
  {
    element: <RedirectIfAuthed />,
    children: [
      {
        path: '/login',
        ...page(async () => ({ Component: (await import('@/features/auth/pages/LoginPage')).LoginPage })),
      },
      {
        path: '/register',
        ...page(async () => ({ Component: (await import('@/features/auth/pages/RegisterPage')).RegisterPage })),
      },
    ],
  },
  {
    path: '/forgot-password',
    ...page(async () => ({
      Component: (await import('@/features/auth/pages/ForgotPasswordPage')).ForgotPasswordPage,
    })),
  },
  {
    path: '/reset-password',
    ...page(async () => ({
      Component: (await import('@/features/auth/pages/ResetPasswordPage')).ResetPasswordPage,
    })),
  },
  // Public: works signed out (offers sign-in/sign-up and returns here).
  {
    path: '/invitations/:token',
    ...page(async () => ({
      Component: (await import('@/features/invitations/AcceptInvitationPage')).AcceptInvitationPage,
    })),
  },
  {
    element: <RequireAuth />,
    children: [
      { path: '/', element: <WorkspaceHome /> },
      {
        path: '/onboarding',
        ...page(async () => ({
          Component: (await import('@/features/workspaces/pages/OnboardingPage')).OnboardingPage,
        })),
      },
      {
        path: '/w/:workspaceId',
        element: <WorkspaceLayout />,
        children: [
          { index: true, element: <WorkspaceIndex /> },
          {
            path: 'my-route',
            ...page(async () => ({ Component: (await import('@/features/driver/MyRoutePage')).MyRoutePage })),
          },
          {
            path: 'routes/:routeId',
            ...page(async () => ({ Component: (await import('@/features/driver/RoutePage')).RoutePage })),
          },
          {
            path: 'overview',
            ...page(async () => ({ Component: (await import('@/features/dashboard/OverviewPage')).OverviewPage })),
          },
          {
            path: 'planner/:planId?',
            ...page(async () => ({ Component: (await import('@/features/planner/PlannerPage')).PlannerPage })),
          },
          {
            path: 'deliveries',
            ...page(async () => ({
              Component: (await import('@/features/deliveries/DeliveriesPage')).DeliveriesPage,
            })),
          },
          {
            path: 'fleet',
            lazy: async () => ({ Component: (await import('@/features/fleet/FleetPage')).FleetPage }),
            children: [
              { index: true, element: <Navigate to="vehicles" replace /> },
              {
                path: 'vehicles',
                ...page(async () => ({ Component: (await import('@/features/fleet/VehiclesTab')).VehiclesTab })),
              },
              {
                path: 'drivers',
                ...page(async () => ({ Component: (await import('@/features/fleet/DriversTab')).DriversTab })),
              },
              {
                path: 'depots',
                ...page(async () => ({ Component: (await import('@/features/fleet/DepotsTab')).DepotsTab })),
              },
            ],
          },
          {
            path: 'reports',
            ...comingSoon(
              'Reports',
              'Distance, fuel and delivery performance from your real route history.',
              'Reporting',
            ),
          },
          {
            path: 'settings',
            lazy: async () => {
              const { SettingsPage } = await import('@/features/settings/SettingsPage')
              return { Component: SettingsPage }
            },
            children: [
              { index: true, element: <Navigate to="general" replace /> },
              {
                path: 'general',
                ...page(async () => ({ Component: (await import('@/features/settings/GeneralTab')).GeneralTab })),
              },
              {
                path: 'costs',
                ...page(async () => ({ Component: (await import('@/features/settings/CostsTab')).CostsTab })),
              },
              {
                path: 'members',
                ...page(async () => ({ Component: (await import('@/features/settings/MembersTab')).MembersTab })),
              },
              {
                path: 'usage',
                ...page(async () => ({ Component: (await import('@/features/settings/UsageTab')).UsageTab })),
              },
            ],
          },
        ],
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
]

// One pathless root so every page shares a friendly error screen (crashes, chunks
// missing after a deploy) and a loading state while a lazy page first downloads.
export const routes: RouteObject[] = [
  { errorElement: <RootErrorBoundary />, hydrateFallbackElement: <RouteLoading />, children: appRoutes },
]

export const router = createBrowserRouter(routes)
