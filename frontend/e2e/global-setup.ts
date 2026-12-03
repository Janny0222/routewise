/** Fail fast with a clear message when the API isn't running. */
export default async function globalSetup() {
  const api = process.env.E2E_API_URL ?? 'http://localhost:8000'
  try {
    const response = await fetch(`${api}/readyz`)
    if (!response.ok) throw new Error(`status ${response.status}`)
  } catch (error) {
    throw new Error(
      `The RouteWise API isn't reachable at ${api} (${String(error)}).\n` +
        'Start it first: docker compose up -d',
    )
  }
}
