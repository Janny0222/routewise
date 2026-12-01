/** Fail fast with a clear message when the API isn't running. */
export default async function globalSetup() {
  try {
    const response = await fetch('http://localhost:8000/readyz')
    if (!response.ok) throw new Error(`status ${response.status}`)
  } catch (error) {
    throw new Error(
      `The RouteWise API isn't reachable at http://localhost:8000 (${String(error)}).\n` +
        'Start it first: docker compose up -d',
    )
  }
}
