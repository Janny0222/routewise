import { zodResolver } from '@hookform/resolvers/zod'
import { MailCheck } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { FormField } from '@/components/FormField'
import { Button } from '@/components/ui/button'
import { errorMessage } from '@/lib/api/errors'
import { AuthLayout } from '../AuthLayout'
import { FormAlert } from '../FormAlert'
import { useForgotPassword } from '../queries'
import { forgotSchema, type ForgotValues } from '../schemas'

export function ForgotPasswordPage() {
  const forgot = useForgotPassword()
  const form = useForm<ForgotValues>({
    resolver: zodResolver(forgotSchema),
    defaultValues: { email: '' },
  })

  const onSubmit = form.handleSubmit((values) => forgot.mutate(values.email))
  const backToSignIn = (
    <Link to="/login" className="text-primary font-semibold underline-offset-4 hover:underline">
      Back to sign in
    </Link>
  )

  if (forgot.isSuccess) {
    return (
      <AuthLayout title="Check your email" footer={backToSignIn}>
        <div className="bg-accent text-accent-foreground flex gap-3 rounded-lg p-4 text-sm">
          <MailCheck className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
          <p>
            If an account exists for <strong>{form.getValues('email')}</strong>, we sent a link to
            reset the password. It works once and expires in 30 minutes.
          </p>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Reset your password"
      description="Enter the email you use for RouteWise and we'll send you a reset link."
      footer={backToSignIn}
    >
      {forgot.isError && <FormAlert>{errorMessage(forgot.error)}</FormAlert>}
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        <FormField
          label="Email"
          type="email"
          autoComplete="email"
          error={form.formState.errors.email?.message}
          {...form.register('email')}
        />
        <Button type="submit" size="lg" disabled={forgot.isPending} className="h-10">
          {forgot.isPending ? 'Sending…' : 'Send reset link'}
        </Button>
      </form>
    </AuthLayout>
  )
}
