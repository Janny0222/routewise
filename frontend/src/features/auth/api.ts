import { api } from '@/lib/api/client'
import { isApiError } from '@/lib/api/errors'
import type { LoginInput, Me, RegisterInput, ResetPasswordInput, User } from '@/lib/api/types'

/** The signed-in user, or `null` when there is no valid session. */
export async function fetchMe(): Promise<Me | null> {
  try {
    const { data } = await api.get<Me>('/auth/me')
    return data
  } catch (error) {
    if (isApiError(error) && error.status === 401) return null
    throw error
  }
}

export async function login(input: LoginInput): Promise<Me> {
  const { data } = await api.post<Me>('/auth/login', input)
  return data
}

export async function register(input: RegisterInput): Promise<User> {
  const { data } = await api.post<User>('/auth/register', input)
  return data
}

export async function logout(): Promise<void> {
  await api.post('/auth/logout')
}

export async function forgotPassword(email: string): Promise<void> {
  await api.post('/auth/forgot-password', { email })
}

export async function resetPassword(input: ResetPasswordInput): Promise<void> {
  await api.post('/auth/reset-password', input)
}
