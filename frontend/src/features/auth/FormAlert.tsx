import { CircleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Alert, AlertDescription } from '@/components/ui/alert'

export function FormAlert({ children }: { children: ReactNode }) {
  return (
    <Alert variant="destructive" role="alert" className="mb-5">
      <CircleAlert />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  )
}
