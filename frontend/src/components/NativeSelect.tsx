import { ChevronDown } from 'lucide-react'
import { useId, type ComponentProps } from 'react'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'

type NativeSelectProps = ComponentProps<'select'> & { label: string; hint?: string; error?: string }

/** Native <select>: right for long lists (time zones) — type-to-search and mobile pickers for free. */
export function NativeSelect({ label, hint, error, className, id, children, ...props }: NativeSelectProps) {
  const autoId = useId()
  const selectId = id ?? autoId
  const noteId = `${selectId}-note`
  return (
    <div className={cn('grid gap-1.5', className)}>
      <Label htmlFor={selectId}>{label}</Label>
      <div className="relative">
        <select
          id={selectId}
          aria-invalid={error ? true : undefined}
          aria-describedby={error || hint ? noteId : undefined}
          className="border-input bg-background focus-visible:ring-ring/40 h-10 w-full appearance-none rounded-md border px-3 pr-9 text-sm outline-none focus-visible:ring-3 disabled:opacity-60"
          {...props}
        >
          {children}
        </select>
        <ChevronDown
          aria-hidden="true"
          className="text-muted-foreground pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2"
        />
      </div>
      {(error || hint) && (
        <p id={noteId} className={cn('text-sm', error ? 'text-destructive' : 'text-muted-foreground')}>
          {error ?? hint}
        </p>
      )}
    </div>
  )
}
