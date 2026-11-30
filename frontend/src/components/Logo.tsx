import { cn } from '@/lib/utils'

type LogoProps = {
  showWordmark?: boolean
  className?: string
}

/** The RouteWise mark: a route ribbon between two stops, on a navy tile. */
export function Logo({ showWordmark = true, className }: LogoProps) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <svg
        role="img"
        aria-label="RouteWise"
        width="28"
        height="28"
        viewBox="0 0 26 26"
        className="shrink-0"
      >
        <rect width="26" height="26" rx="8" className="fill-[#0f172a] dark:fill-[#1e293b]" />
        <path
          d="M6 18c3 0 4-10 7-10s4 7 7 7"
          fill="none"
          stroke="#14b8a6"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
        <circle cx="6" cy="18" r="2.2" fill="#22d3ee" />
        <circle cx="20" cy="15" r="2.2" fill="#ffffff" />
      </svg>
      {showWordmark && (
        <span aria-hidden="true" className="text-base font-extrabold tracking-tight">
          RouteWise
        </span>
      )}
    </span>
  )
}
