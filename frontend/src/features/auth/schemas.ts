import { z } from 'zod'

// Mirrors the backend rules in app/schemas/auth.py so most mistakes are caught
// before a round trip. The server stays the source of truth.
const email = z
  .string()
  .trim()
  .min(1, 'Enter your email address.')
  .pipe(z.email('Enter a valid email address.'))

const newPassword = z
  .string()
  .min(10, 'Use at least 10 characters.')
  .max(128, 'Use at most 128 characters.')

export const loginSchema = z.object({
  email,
  password: z.string().min(1, 'Enter your password.'),
})
export type LoginValues = z.infer<typeof loginSchema>

export const registerSchema = z
  .object({
    full_name: z.string().trim().min(1, 'Enter your name.').max(120, 'Use at most 120 characters.'),
    email,
    password: newPassword,
  })
  .refine((v) => v.password.trim().toLowerCase() !== v.email.toLowerCase(), {
    path: ['password'],
    message: "Password can't be the same as your email.",
  })
export type RegisterValues = z.infer<typeof registerSchema>

export const forgotSchema = z.object({ email })
export type ForgotValues = z.infer<typeof forgotSchema>

export const resetSchema = z
  .object({ password: newPassword, confirm: z.string() })
  .refine((v) => v.password === v.confirm, {
    path: ['confirm'],
    message: "Passwords don't match.",
  })
export type ResetValues = z.infer<typeof resetSchema>
