import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download, FileUp } from 'lucide-react'
import { useState } from 'react'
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
import { Label } from '@/components/ui/label'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import { deliveriesApi, deliveryKeys } from './api'

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

export function ImportDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const workspace = useCurrentWorkspace()
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const preview = useMutation({ mutationFn: (f: File) => deliveriesApi.preview(workspace.id, f) })
  const run = useMutation({
    mutationFn: (f: File) => deliveriesApi.import(workspace.id, f),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: deliveryKeys.all(workspace.id) }),
  })

  const reset = (next: boolean) => {
    onOpenChange(next)
    if (!next) {
      setFile(null)
      preview.reset()
      run.reset()
    }
  }

  const problems = preview.data?.rows.filter((r) => Object.keys(r.errors).length > 0) ?? []

  return (
    <Dialog open={open} onOpenChange={reset}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Import deliveries from CSV</DialogTitle>
          <DialogDescription>
            Up to 500 rows. Times without a zone are read in {workspace.timezone.replaceAll('_', ' ')} time.
            Rows with latitude and longitude are placed on the map right away.
          </DialogDescription>
        </DialogHeader>

        {run.data ? (
          <output className="bg-accent text-accent-foreground block rounded-lg p-4 text-sm font-medium">
            Imported {plural(run.data.created, 'delivery', 'deliveries')}.
            {run.data.skipped > 0 && ` ${plural(run.data.skipped, 'row was', 'rows were')} skipped.`}
          </output>
        ) : (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <div className="grid flex-1 gap-1.5">
                <Label htmlFor="csv-file">CSV file</Label>
                <Input
                  id="csv-file"
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(e) => {
                    const chosen = e.target.files?.[0] ?? null
                    setFile(chosen)
                    run.reset()
                    if (chosen) preview.mutate(chosen)
                  }}
                />
              </div>
              <Button asChild variant="outline">
                <a href={deliveriesApi.templateUrl(workspace.id)} download>
                  <Download aria-hidden="true" />
                  Download template
                </a>
              </Button>
            </div>

            {preview.isPending && <p className="text-muted-foreground text-sm">Checking the file…</p>}
            {preview.isError && <FormAlert>{errorMessage(preview.error)}</FormAlert>}
            {run.isError && <FormAlert>{errorMessage(run.error)}</FormAlert>}

            {preview.data && (
              <div className="grid gap-3">
                <p className="text-sm">
                  <strong>{plural(preview.data.valid, 'row is', 'rows are')} ready.</strong>{' '}
                  {problems.length > 0 && (
                    <span>{plural(problems.length, 'row has', 'rows have')} problems and will be skipped.</span>
                  )}
                </p>
                {problems.length > 0 && (
                  <ul aria-label="Rows with problems" className="divide-y rounded-lg border text-sm">
                    {problems.map((r) => (
                      <li key={r.row} className="p-3">
                        <p className="font-semibold">
                          Row {r.row}
                          {r.values.reference ? `, ${r.values.reference}` : ''}
                        </p>
                        <ul className="text-destructive mt-1 list-disc pl-5">
                          {Object.entries(r.errors).map(([column, message]) => (
                            <li key={column}>
                              <span className="font-mono">{column}</span>: {message}
                            </li>
                          ))}
                        </ul>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </>
        )}

        <DialogFooter>
          {run.data ? (
            <Button onClick={() => reset(false)}>Done</Button>
          ) : (
            <Button
              disabled={!file || !preview.data || preview.data.valid === 0 || run.isPending}
              onClick={() => file && run.mutate(file)}
            >
              <FileUp aria-hidden="true" />
              {run.isPending ? 'Importing…' : `Import ${plural(preview.data?.valid ?? 0, 'delivery', 'deliveries')}`}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
