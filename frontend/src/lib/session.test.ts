import { QueryClient, QueryObserver } from '@tanstack/react-query'
import { describe, expect, it } from 'vitest'
import { handleSessionExpired } from './session'

describe('handleSessionExpired', () => {
  it('settles an in-flight "me" query as signed out instead of leaving it pending', async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    queryClient.setQueryData(['workspaces'], [{ id: 'secret' }])
    let resolveMe: (value: null) => void = () => {}
    const observer = new QueryObserver(queryClient, {
      queryKey: ['me'],
      queryFn: () => new Promise<null>((resolve) => (resolveMe = resolve)),
    })
    const unsubscribe = observer.subscribe(() => {})

    // The refresh failed while /auth/me was still waiting on its own 401.
    handleSessionExpired(queryClient)
    resolveMe(null)
    await new Promise((r) => setTimeout(r, 0))

    expect(observer.getCurrentResult().status).toBe('success')
    expect(observer.getCurrentResult().data).toBeNull()
    expect(queryClient.getQueryData(['workspaces'])).toBeUndefined()
    unsubscribe()
  })
})
