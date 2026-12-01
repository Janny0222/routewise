import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import { ForgotPasswordPage } from '@/features/auth/pages/ForgotPasswordPage'
import { LoginPage } from '@/features/auth/pages/LoginPage'
import { RegisterPage } from '@/features/auth/pages/RegisterPage'
import { ResetPasswordPage } from '@/features/auth/pages/ResetPasswordPage'
import { RedirectIfAuthed, RequireAuth } from '@/features/auth/RequireAuth'
import { OverviewPage } from '@/features/dashboard/OverviewPage'
import { AcceptInvitationPage } from '@/features/invitations/AcceptInvitationPage'
import { ComingSoonPage } from '@/features/placeholders/ComingSoonPage'
import { settingsRoutes } from '@/features/settings/routes'
import { OnboardingPage } from '@/features/workspaces/pages/OnboardingPage'
import { WorkspaceHome } from '@/features/workspaces/pages/WorkspaceHome'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'

const upcoming = {
  planner: (
    <ComingSoonPage
      title="Route Planner"
      description="Pick a depot, vehicles and deliveries, then let RouteWise build the routes on a live map."
      phase="Route planning"
    />
  ),
  deliveries: (
    <ComingSoonPage
      title="Deliveries"
      description="Add and import deliveries, check addresses on the map and track each stop's status."
      phase="Delivery management"
    />
  ),
  fleet: (
    <ComingSoonPage
      title="Fleet"
      description="Manage depots, vehicles, capacities and drivers."
      phase="Fleet management"
    />
  ),
  reports: (
    <ComingSoonPage
      title="Reports"
      description="Distance, fuel and delivery performance from your real route history."
      phase="Reporting"
    />
  ),
}

export const routes: RouteObject[] = [
  {
    element: <RedirectIfAuthed />,
    children: [
      { path: '/login', element: <LoginPage /> },
      { path: '/register', element: <RegisterPage /> },
    ],
  },
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/reset-password', element: <ResetPasswordPage /> },
  // Public: works signed out (offers sign-in/sign-up and returns here).
  { path: '/invitations/:token', element: <AcceptInvitationPage /> },
  {
    element: <RequireAuth />,
    children: [
      { path: '/', element: <WorkspaceHome /> },
      { path: '/onboarding', element: <OnboardingPage /> },
      {
        path: '/w/:workspaceId',
        element: <WorkspaceLayout />,
        children: [
          { index: true, element: <Navigate to="overview" replace /> },
          { path: 'overview', element: <OverviewPage /> },
          { path: 'planner', element: upcoming.planner },
          { path: 'deliveries', element: upcoming.deliveries },
          { path: 'fleet', element: upcoming.fleet },
          { path: 'reports', element: upcoming.reports },
          settingsRoutes,
        ],
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
]

export const router = createBrowserRouter(routes)
