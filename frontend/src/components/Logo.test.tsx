import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Logo } from './Logo'

describe('Logo', () => {
  it('renders the wordmark with an accessible name', () => {
    render(<Logo />)

    expect(screen.getByRole('img', { name: 'RouteWise' })).toBeInTheDocument()
    expect(screen.getByText('RouteWise')).toBeInTheDocument()
  })

  it('can render the mark alone, still named for screen readers', () => {
    render(<Logo showWordmark={false} />)

    expect(screen.getByRole('img', { name: 'RouteWise' })).toBeInTheDocument()
    expect(screen.queryByText('RouteWise')).not.toBeInTheDocument()
  })
})
