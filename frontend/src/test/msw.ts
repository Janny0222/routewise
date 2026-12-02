import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'

/** Absolute URL for an API path, matching what axios requests in jsdom. */
export const apiUrl = (path: string) => `http://localhost:3000/api/v1${path}`

/** Shared MSW server. Tests add handlers with `server.use(...)`. The top bar's
 * notification bell polls on every workspace page, so an empty inbox is the default. */
export const server = setupServer(
  http.get(apiUrl('/workspaces/:workspaceId/notifications'), () =>
    HttpResponse.json({ items: [], unread_count: 0 }),
  ),
)
