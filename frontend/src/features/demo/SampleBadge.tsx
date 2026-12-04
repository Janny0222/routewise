import { Badge } from '@/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

export const SAMPLE_TOOLTIP =
  "Delivery outcomes in this demo were generated, including today's first stops; routes were optimized by OR-Tools."

/** Marks figures that include the demo's generated outcomes, so none pass as real. */
export function SampleBadge({ label = 'Includes sample history' }: { label?: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant="outline" tabIndex={0} title={SAMPLE_TOOLTIP}>
          {label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{SAMPLE_TOOLTIP}</TooltipContent>
    </Tooltip>
  )
}
