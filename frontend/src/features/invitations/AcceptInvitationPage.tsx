import { Link, useNavigate, useParams } from 'react-router'
import { Button } from '@/components/ui/button'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { FormAlert } from '@/features/auth/FormAlert'
import { useMe } from '@/features/auth/queries'
import { useSignOut } from '@/layouts/account'
import { useAcceptInvitation } from '@/features/settings/queries'
import { errorMessage, isApiError } from '@/lib/api/errors'
import { workspacePath } from '@/layouts/nav-items'

const linkClass = 'text-primary font-semibold underline-offset-4 hover:underline'

/** `/invitations/:token` — works signed out (sign in or sign up, then come back). */
export function AcceptInvitationPage() {
  const { token = '' } = useParams()
  const me = useMe()
  const accept = useAcceptInvitation()
  const navigate = useNavigate()
  const signOut = useSignOut(`/invitations/${token}`)
  const here = encodeURIComponent(`/invitations/${token}`)

  if (me.isPending) return null

  if (!me.data) {
    return (
      <AuthLayout
        title="You're invited to RouteWise"
        description="Sign in, or create an account, with the email address the invitation was sent to. You'll come back here to accept."
      >
        <div className="grid gap-3">
          <Button asChild size="lg" className="h-10">
            <Link to={`/login?next=${here}`}>Sign in to accept</Link>
          </Button>
          <Button asChild size="lg" variant="outline" className="h-10">
            <Link to={`/register?next=${here}`}>Create an account</Link>
          </Button>
        </div>
      </AuthLayout>
    )
  }

  const onAccept = async () => {
    try {
      const workspace = await accept.mutateAsync(token)
      navigate(workspacePath(workspace.id), { replace: true })
    } catch {
      // Shown below.
    }
  }

  const mismatch = isApiError(accept.error) && accept.error.code === 'INVITATION_EMAIL_MISMATCH'

  return (
    <AuthLayout
      title="Join a workspace"
      description={<>You're signed in as {me.data.user.email}.</>}
      footer={
        mismatch ? (
          <>
            Wrong account?{' '}
            <button type="button" onClick={signOut} className={linkClass}>
              Sign out
            </button>{' '}
            and sign in with the invited email.
          </>
        ) : (
          <Link to="/" className={linkClass}>
            Not now
          </Link>
        )
      }
    >
      {accept.isError && <FormAlert>{errorMessage(accept.error)}</FormAlert>}
      <Button size="lg" className="h-10 w-full" disabled={accept.isPending} onClick={onAccept}>
        {accept.isPending ? 'Joining…' : 'Accept invitation'}
      </Button>
    </AuthLayout>
  )
}
