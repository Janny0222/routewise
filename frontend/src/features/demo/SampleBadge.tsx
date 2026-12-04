import { Badge } from '@/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

export const SAMPLE_TOOLTIP =
  'Outcomes before today were generated for the demo; routes were optimized by OR-Tools.'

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
