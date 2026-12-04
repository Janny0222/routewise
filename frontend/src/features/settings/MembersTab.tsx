import { zodResolver } from '@hookform/resolvers/zod'
import { Copy, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { z } from 'zod'
import { FormField } from '@/components/FormField'
import { NativeSelect } from '@/components/NativeSelect'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { useIsGuest, useMe } from '@/features/auth/queries'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage, isApiError } from '@/lib/api/errors'
import type { InvitationCreated, Member, Role } from '@/lib/api/types'
import { assignableRoles, canManageMembers, roleDescriptions, roleLabels } from '@/lib/permissions'
import {
  useChangeRole,
  useCreateInvitation,
  useInvitations,
  useMembers,
  useRemoveMember,
  useRevokeInvitation,
} from './queries'
import { SettingsSection } from './SettingsPage'

const dateFormat = new Intl.DateTimeFormat('en-PH', { day: 'numeric', month: 'short', year: 'numeric' })

export function MembersTab() {
  const workspace = useCurrentWorkspace()
  const guest = useIsGuest()
  const manage = canManageMembers(workspace.role) && !guest
  const members = useMembers(workspace.id)
  const invitations = useInvitations(workspace.id, manage)
  const [inviteOpen, setInviteOpen] = useState(false)

  return (
    <div className="grid gap-6">
      <SettingsSection title="Members" description="People with access to this workspace and what they can do.">
        {manage && (
          <Button className="mb-5" onClick={() => setInviteOpen(true)}>
            <UserPlus aria-hidden="true" />
            Invite member
          </Button>
        )}
        {members.isPending ? (
          <Skeleton className="h-40" />
        ) : members.isError ? (
          <FormAlert>{errorMessage(members.error)}</FormAlert>
        ) : (
          <MembersTable members={members.data} />
        )}
      </SettingsSection>

      {manage && (invitations.data?.length ?? 0) > 0 && (
        <SettingsSection title="Pending invitations" description="Invitations expire after 7 days.">
          <ul className="divide-y">
            {invitations.data?.map((inv) => <PendingInvitation key={inv.id} id={inv.id} email={inv.email} role={inv.role} expires={inv.expires_at} />)}
          </ul>
        </SettingsSection>
      )}

      {manage && <InviteDialog open={inviteOpen} onOpenChange={setInviteOpen} />}
    </div>
  )
}

function MembersTable({ members }: { members: Member[] }) {
  const workspace = useCurrentWorkspace()
  const me = useMe()
  const myId = me.data?.user.id
  const allowed = assignableRoles(workspace.role)
  const changeRole = useChangeRole(workspace.id)

  return (
    <div className="-mx-6 overflow-x-auto">
      <table aria-label="Members" className="w-full min-w-[560px] text-sm">
        <thead>
          <tr className="text-muted-foreground border-b text-left text-xs">
            <th scope="col" className="px-6 py-2 font-semibold">Name</th>
            <th scope="col" className="px-3 py-2 font-semibold">Role</th>
            <th scope="col" className="px-3 py-2 font-semibold">Joined</th>
            <th scope="col" className="px-6 py-2"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {members.map((m) => {
            const isMe = m.user_id === myId
            const canChange = !isMe && m.role !== 'owner' && allowed.includes(m.role)
            return (
              <tr key={m.user_id}>
                <td className="px-6 py-3">
                  <div className="font-semibold">
                    {m.full_name}
                    {isMe && <span className="text-muted-foreground font-normal"> (you)</span>}
                  </div>
                  <div className="text-muted-foreground">{m.email}</div>
                </td>
                <td className="px-3 py-3">
                  {canChange ? (
                    <select
                      aria-label={`Role for ${m.full_name}`}
                      value={m.role}
                      disabled={changeRole.isPending}
                      onChange={(e) =>
                        changeRole.mutate(
                          { userId: m.user_id, role: e.target.value as Role },
                          {
                            onSuccess: () => toast.success(`${m.full_name} is now ${roleLabels[e.target.value as Role].toLowerCase()}.`),
                            onError: (err) => toast.error(errorMessage(err)),
                          },
                        )
                      }
                      className="border-input bg-background h-9 rounded-md border px-2"
                    >
                      {allowed.map((r) => (
                        <option key={r} value={r}>
                          {roleLabels[r]}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <Badge variant={m.role === 'owner' ? 'default' : 'secondary'}>{roleLabels[m.role]}</Badge>
                  )}
                </td>
                <td className="text-muted-foreground px-3 py-3 font-mono text-xs">
                  {dateFormat.format(new Date(m.joined_at))}
                </td>
                <td className="px-6 py-3 text-right">
                  <MemberAction member={m} isMe={isMe} canRemove={canChange} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function MemberAction({ member, isMe, canRemove }: { member: Member; isMe: boolean; canRemove: boolean }) {
  const workspace = useCurrentWorkspace()
  const remove = useRemoveMember(workspace.id)
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const leaving = isMe && member.role !== 'owner'
  if (!leaving && !canRemove) return null

  const onConfirm = async () => {
    try {
      await remove.mutateAsync(member.user_id)
      setOpen(false)
      if (leaving) {
        toast.success(`You left ${workspace.name}.`)
        navigate('/', { replace: true })
      } else {
        toast.success(`${member.full_name} was removed.`)
      }
    } catch {
      // Shown in the dialog.
    }
  }

  return (
    <>
      <Button variant="ghost" size="sm" onClick={() => setOpen(true)} aria-label={leaving ? 'Leave workspace' : `Remove ${member.full_name}`}>
        {leaving ? 'Leave' : 'Remove'}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{leaving ? `Leave ${workspace.name}?` : `Remove ${member.full_name}?`}</DialogTitle>
            <DialogDescription>
              {leaving
                ? "You'll lose access right away. An admin can invite you again."
                : `${member.full_name} loses access to ${workspace.name} right away.`}
            </DialogDescription>
          </DialogHeader>
          {remove.isError && <FormAlert>{errorMessage(remove.error)}</FormAlert>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={onConfirm}>
              {leaving ? 'Leave workspace' : 'Remove member'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

function PendingInvitation({ id, email, role, expires }: { id: string; email: string; role: Role; expires: string }) {
  const workspace = useCurrentWorkspace()
  const revoke = useRevokeInvitation(workspace.id)
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
      <div>
        <div className="font-semibold">{email}</div>
        <div className="text-muted-foreground">
          {roleLabels[role]}, expires {dateFormat.format(new Date(expires))}
        </div>
      </div>
      <Button
        variant="outline"
        size="sm"
        disabled={revoke.isPending}
        onClick={() =>
          revoke.mutate(id, {
            onSuccess: () => toast.success(`Invitation for ${email} revoked.`),
            onError: (err) => toast.error(errorMessage(err)),
          })
        }
      >
        Revoke
      </Button>
    </li>
  )
}

const inviteSchema = z.object({
  email: z.string().trim().min(1, 'Enter their email address.').pipe(z.email('Enter a valid email address.')),
  role: z.enum(['admin', 'dispatcher', 'driver', 'viewer']),
})
type InviteValues = z.infer<typeof inviteSchema>

function InviteDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const workspace = useCurrentWorkspace()
  const roles = assignableRoles(workspace.role)
  const create = useCreateInvitation(workspace.id)
  const [created, setCreated] = useState<InvitationCreated | null>(null)
  const form = useForm<InviteValues>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: '', role: 'dispatcher' },
  })
  const role = useWatch({ control: form.control, name: 'role' })

  const close = (next: boolean) => {
    onOpenChange(next)
    if (!next) {
      setCreated(null)
      create.reset()
      form.reset()
    }
  }

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      setCreated(await create.mutateAsync(values))
    } catch (error) {
      if (isApiError(error) && ['ALREADY_MEMBER', 'INVITATION_PENDING'].includes(error.code)) {
        form.setError('email', { message: error.message })
      }
    }
  })

  const copy = async () => {
    if (!created) return
    try {
      await navigator.clipboard.writeText(created.accept_url)
      toast.success('Link copied.')
    } catch {
      toast.error("Couldn't copy. Select the link and copy it manually.")
    }
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent>
        {created ? (
          <>
            <DialogHeader>
              <DialogTitle>Invitation ready</DialogTitle>
              <DialogDescription>
                RouteWise doesn't send email yet, so share this link with {created.email}. It works
                once, only for that email address, and expires in 7 days.
              </DialogDescription>
            </DialogHeader>
            <div className="flex gap-2">
              <Input readOnly aria-label="Invitation link" value={created.accept_url} onFocus={(e) => e.target.select()} className="font-mono text-xs" />
              <Button onClick={copy}>
                <Copy aria-hidden="true" />
                Copy link
              </Button>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => close(false)}>
                Done
              </Button>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={onSubmit} noValidate className="grid gap-5">
            <DialogHeader>
              <DialogTitle>Invite a member</DialogTitle>
              <DialogDescription>They join {workspace.name} with the role you choose.</DialogDescription>
            </DialogHeader>
            {create.isError && !form.formState.errors.email && <FormAlert>{errorMessage(create.error)}</FormAlert>}
            <FormField
              label="Email"
              type="email"
              autoComplete="off"
              error={form.formState.errors.email?.message}
              {...form.register('email')}
            />
            <NativeSelect label="Role" hint={roleDescriptions[role]} {...form.register('role')}>
              {roles.map((r) => (
                <option key={r} value={r}>
                  {roleLabels[r]}
                </option>
              ))}
            </NativeSelect>
            <DialogFooter>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? 'Creating…' : 'Create invitation'}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
