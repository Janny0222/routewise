import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { FormField } from '@/components/FormField'
import { Button } from '@/components/ui/button'
import { isApiError, toFieldErrors } from '@/lib/api/errors'
import { safeNext } from '@/lib/safe-redirect'
import { AuthLayout } from '../AuthLayout'
import { FormAlert } from '../FormAlert'
import { useRegister } from '../queries'
import { registerSchema, type RegisterValues } from '../schemas'

export function RegisterPage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const next = safeNext(params.get('next'))
  const registerUser = useRegister()
  const form = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { full_name: '', email: '', password: '' },
  })
  const { errors } = form.formState

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await registerUser.mutateAsync(values)
      navigate(next, { replace: true })
    } catch (error) {
      if (!isApiError(error)) return
      if (error.code === 'EMAIL_TAKEN') {
        form.setError('email', { message: error.message })
      } else if (error.code === 'VALIDATION_ERROR') {
        for (const [field, message] of Object.entries(toFieldErrors(error))) {
          if (field in values) form.setError(field as keyof RegisterValues, { message })
        }
      }
    }
  })

  const err = registerUser.error
  const showAlert = isApiError(err) && !['EMAIL_TAKEN', 'VALIDATION_ERROR'].includes(err.code)
  const loginHref = next === '/' ? '/login' : `/login?next=${encodeURIComponent(next)}`

  return (
    <AuthLayout
      title="Create your account"
      description="Set up a workspace for your fleet in a couple of minutes."
      footer={
        <>
          Already have an account?{' '}
          <Link to={loginHref} className="text-primary font-semibold underline-offset-4 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      {showAlert && <FormAlert>{err.message}</FormAlert>}
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        <FormField
          label="Full name"
          autoComplete="name"
          error={errors.full_name?.message}
          {...form.register('full_name')}
        />
        <FormField
          label="Email"
          type="email"
          autoComplete="email"
          error={errors.email?.message}
          {...form.register('email')}
        />
        <FormField
          label="Password"
          type="password"
          autoComplete="new-password"
          hint="At least 10 characters."
          error={errors.password?.message}
          {...form.register('password')}
        />
        <Button type="submit" size="lg" disabled={registerUser.isPending} className="mt-1 h-10">
          {registerUser.isPending ? 'Creating account…' : 'Create account'}
        </Button>
      </form>
    </AuthLayout>
  )
}
