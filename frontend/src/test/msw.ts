import { setupServer } from 'msw/node'

/** Shared MSW server. Tests add handlers with `server.use(...)`. */
export const server = setupServer()

/** Absolute URL for an API path, matching what axios requests in jsdom. */
export const apiUrl = (path: string) => `http://localhost:3000/api/v1${path}`
