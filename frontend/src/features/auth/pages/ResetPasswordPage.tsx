import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { FormField } from '@/components/FormField'
import { Button } from '@/components/ui/button'
import { errorMessage, isApiError } from '@/lib/api/errors'
import { AuthLayout } from '../AuthLayout'
import { FormAlert } from '../FormAlert'
import { useResetPassword } from '../queries'
import { resetSchema, type ResetValues } from '../schemas'

const requestNewLink = (
  <Link to="/forgot-password" className="text-primary font-semibold underline-offset-4 hover:underline">
    Request a new link
  </Link>
)

export function ResetPasswordPage() {
  const [params] = useSearchParams()
  const token = params.get('token')
  const navigate = useNavigate()
  const reset = useResetPassword()
  const form = useForm<ResetValues>({
    resolver: zodResolver(resetSchema),
    defaultValues: { password: '', confirm: '' },
  })
  const { errors } = form.formState

  if (!token) {
    return (
      <AuthLayout
        title="This reset link is incomplete"
        description="Open the link from your email again, or request a new one."
        footer={requestNewLink}
      >
        {null}
      </AuthLayout>
    )
  }

  const onSubmit = form.handleSubmit(async ({ password }) => {
    try {
      await reset.mutateAsync({ token, password })
      toast.success('Password updated. Sign in with your new password.')
      navigate('/login', { replace: true })
    } catch {
      // Shown below.
    }
  })

  const invalidToken = isApiError(reset.error) && reset.error.code === 'RESET_TOKEN_INVALID'

  return (
    <AuthLayout
      title="Choose a new password"
      description="Signing in with the new password ends your other sessions."
      footer={requestNewLink}
    >
      {reset.isError && (
        <FormAlert>
          {errorMessage(reset.error)}
          {invalidToken && <> {requestNewLink}.</>}
        </FormAlert>
      )}
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        <FormField
          label="New password"
          type="password"
          autoComplete="new-password"
          hint="At least 10 characters."
          error={errors.password?.message}
          {...form.register('password')}
        />
        <FormField
          label="Confirm new password"
          type="password"
          autoComplete="new-password"
          error={errors.confirm?.message}
          {...form.register('confirm')}
        />
        <Button type="submit" size="lg" disabled={reset.isPending} className="h-10">
          {reset.isPending ? 'Saving…' : 'Set new password'}
        </Button>
      </form>
    </AuthLayout>
  )
}
