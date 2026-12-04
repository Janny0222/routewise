import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { FormField } from '@/components/FormField'
import { Button } from '@/components/ui/button'
import { isApiError } from '@/lib/api/errors'
import { safeNext } from '@/lib/safe-redirect'
import { AuthLayout } from '../AuthLayout'
import { FormAlert } from '../FormAlert'
import { useLogin } from '../queries'
import { loginSchema, type LoginValues } from '../schemas'

export function LoginPage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const next = safeNext(params.get('next'))
  const login = useLogin()
  const form = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '' },
  })
  const { errors } = form.formState

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await login.mutateAsync(values)
      navigate(next, { replace: true })
    } catch {
      // Shown via login.error below.
    }
  })

  const serverError = isApiError(login.error) ? login.error : null
  const withNext = (path: string) =>
    next === '/' ? path : `${path}?next=${encodeURIComponent(next)}`

  return (
    <AuthLayout
      title="Sign in to RouteWise"
      description="Plan and track your delivery routes."
      footer={
        <>
          New to RouteWise?{' '}
          <Link to={withNext('/register')} className="text-primary font-semibold underline-offset-4 hover:underline">
            Create an account
          </Link>
          {' · '}
          <Link to="/demo" className="text-primary font-semibold underline-offset-4 hover:underline">
            Try the demo
          </Link>
        </>
      }
    >
      {params.get('expired') === 'demo' && !login.isError && (
        <output className="bg-muted mb-5 block rounded-lg border px-4 py-3 text-sm">
          Your demo expired.{' '}
          <Link to="/demo" className="text-primary font-semibold underline-offset-4 hover:underline">
            Start a new one.
          </Link>
        </output>
      )}
      {login.isError && (
        <FormAlert>
          {serverError?.code === 'RATE_LIMITED'
            ? `Too many attempts. Try again in ${String(serverError.details.retry_after_s ?? 60)} seconds.`
            : (serverError?.message ?? "Couldn't sign in. Try again.")}
        </FormAlert>
      )}
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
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
          autoComplete="current-password"
          error={errors.password?.message}
          labelAside={
            <Link to="/forgot-password" className="text-primary text-sm font-medium underline-offset-4 hover:underline">
              Forgot password?
            </Link>
          }
          {...form.register('password')}
        />
        <Button type="submit" size="lg" disabled={login.isPending} className="mt-1 h-10">
          {login.isPending ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>
    </AuthLayout>
  )
}
