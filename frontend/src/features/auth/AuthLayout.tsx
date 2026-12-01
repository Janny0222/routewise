import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Logo } from '@/components/Logo'
import { useApplyTheme } from '@/hooks/use-theme'

type AuthLayoutProps = {
  title: string
  description?: ReactNode
  children: ReactNode
  footer?: ReactNode
}

/** Split auth screen: the form on the left, a quiet route-map panel on wide screens. */
export function AuthLayout({ title, description, children, footer }: AuthLayoutProps) {
  useApplyTheme()
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <main className="flex flex-col px-4 py-8 sm:px-10">
        <Link to="/" className="w-fit rounded-md">
          <Logo />
        </Link>
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">
          <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
          {description && <div className="text-muted-foreground mt-2 text-sm">{description}</div>}
          <div className="mt-8">{children}</div>
          {footer && <div className="text-muted-foreground mt-8 text-sm">{footer}</div>}
        </div>
      </main>
      <aside
        aria-hidden="true"
        className="relative hidden overflow-hidden bg-[#0f172a] lg:block dark:bg-[#0d1528]"
      >
        <RoutePanel />
      </aside>
    </div>
  )
}

function RoutePanel() {
  return (
    <svg className="absolute inset-0 h-full w-full" viewBox="0 0 600 800" preserveAspectRatio="xMidYMid slice">
      <defs>
        <pattern id="contours" width="120" height="120" patternUnits="userSpaceOnUse">
          <path d="M0 60 Q30 40 60 60 T120 60" fill="none" stroke="rgb(148 163 184 / 0.12)" />
          <path d="M0 100 Q30 80 60 100 T120 100" fill="none" stroke="rgb(148 163 184 / 0.07)" />
        </pattern>
      </defs>
      <rect width="600" height="800" fill="url(#contours)" />
      <path
        d="M120 640 C180 520 260 560 300 450 S420 300 470 210"
        fill="none"
        stroke="#14b8a6"
        strokeWidth="5"
        strokeLinecap="round"
      />
      <path
        d="M120 640 C160 600 210 680 300 660 S440 600 500 520"
        fill="none"
        stroke="#7c3aed"
        strokeWidth="5"
        strokeLinecap="round"
        strokeDasharray="1 0"
        opacity="0.85"
      />
      {[
        [300, 450, '#14b8a6', '1'],
        [470, 210, '#14b8a6', '2'],
        [300, 660, '#7c3aed', '1'],
        [500, 520, '#7c3aed', '2'],
      ].map(([x, y, c, n]) => (
        <g key={`${x}-${y}`}>
          <circle cx={x} cy={y} r="14" fill={c as string} stroke="#0f172a" strokeWidth="4" />
          <text x={x} y={Number(y) + 4} textAnchor="middle" fontSize="12" fontWeight="700" fill="#fff">
            {n}
          </text>
        </g>
      ))}
      <circle cx="120" cy="640" r="16" fill="#e2e8f0" stroke="#22d3ee" strokeWidth="5" />
      <text x="60" y="110" fill="#e2e8f0" fontSize="34" fontWeight="800" letterSpacing="-1">
        Smarter routes.
      </text>
      <text x="60" y="152" fill="#94a3b8" fontSize="34" fontWeight="800" letterSpacing="-1">
        Better deliveries.
      </text>
    </svg>
  )
}
