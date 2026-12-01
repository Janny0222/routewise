import { screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { ComingSoonPage } from '@/features/placeholders/ComingSoonPage'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { OverviewPage } from './OverviewPage'

const ws = fixtures.workspace

const routes = [
  {
    path: '/w/:workspaceId',
    element: <WorkspaceLayout />,
    children: [
      { path: 'overview', element: <OverviewPage /> },
      {
        path: 'fleet',
        element: (
          <ComingSoonPage
            title="Fleet"
            description="Manage vehicles, capacities and drivers."
            phase="Fleet management"
          />
        ),
      },
    ],
  },
]

function setup(path: string, role: 'owner' | 'viewer' = 'owner') {
  server.use(http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...ws, role })))
  return renderRoutes(routes, {
    initialEntries: [path],
    me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]),
  })
}

describe('OverviewPage', () => {
  it('greets the user by first name', async () => {
    setup(`/w/${ws.id}/overview`)

    expect(await screen.findByRole('heading', { level: 1, name: /, Jan$/ })).toBeInTheDocument()
  })

  it('shows real workspace facts', async () => {
    setup(`/w/${ws.id}/overview`)

    const facts = await screen.findByRole('region', { name: 'Workspace' })
    expect(within(facts).getByText('Asia/Manila')).toBeInTheDocument()
    expect(within(facts).getByText('Owner')).toBeInTheDocument()
    expect(within(facts).getByText('PHP')).toBeInTheDocument()
  })

  it('lists setup steps honestly, with only working steps clickable', async () => {
    setup(`/w/${ws.id}/overview`)

    const steps = await screen.findByRole('list', { name: 'Setup steps' })
    const items = within(steps).getAllByRole('listitem')
    expect(items).toHaveLength(5)
    expect(within(items[0]).getByRole('link', { name: 'Invite your team' })).toHaveAttribute(
      'href',
      `/w/${ws.id}/settings/members`,
    )
    const links: [number, string, string][] = [
      [1, 'Add your depot', 'fleet/depots'],
      [2, 'Add vehicles', 'fleet/vehicles'],
      [3, 'Import deliveries', 'deliveries'],
    ]
    for (const [index, name, path] of links) {
      expect(within(items[index]).getByRole('link', { name })).toHaveAttribute('href', `/w/${ws.id}/${path}`)
    }
    expect(within(items[4]).queryByRole('link')).not.toBeInTheDocument()
    expect(within(items[4]).getByText('Coming soon')).toBeInTheDocument()
  })

  it('does not offer team invites to roles that cannot invite', async () => {
    setup(`/w/${ws.id}/overview`, 'viewer')

    const steps = await screen.findByRole('list', { name: 'Setup steps' })
    expect(within(steps).queryByRole('link', { name: 'Invite your team' })).not.toBeInTheDocument()
  })
})

describe('ComingSoonPage', () => {
  it('describes what the page will do instead of showing fake data', async () => {
    setup(`/w/${ws.id}/fleet`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Fleet' })).toBeInTheDocument()
    expect(screen.getByText('Manage vehicles, capacities and drivers.')).toBeInTheDocument()
  })
})
