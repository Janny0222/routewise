import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { makeQueryClient } from '@/test/render'
import { LocationPicker } from './LocationPicker'

vi.mock('./MapCanvas', () => ({ MapCanvas: () => <div data-testid="map" /> }))

function setup() {
  const onChange = vi.fn()
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <LocationPicker workspaceId="ws-1" value={null} onChange={onChange} />
    </QueryClientProvider>,
  )
  return { onChange, user: userEvent.setup() }
}

describe('LocationPicker without a mouse', () => {
  it('places the pin from typed coordinates', async () => {
    const { onChange, user } = setup()

    await user.click(screen.getByRole('button', { name: 'Enter coordinates instead' }))
    await user.type(screen.getByLabelText('Latitude'), '14.5866')
    await user.type(screen.getByLabelText('Longitude'), '121.0614')
    await user.click(screen.getByRole('button', { name: 'Place pin' }))

    expect(onChange).toHaveBeenCalledWith({ lat: 14.5866, lng: 121.0614, label: null, source: 'manual' })
  })

  it('rejects coordinates outside the valid range', async () => {
    const { onChange, user } = setup()

    await user.click(screen.getByRole('button', { name: 'Enter coordinates instead' }))
    await user.type(screen.getByLabelText('Latitude'), '95')
    await user.type(screen.getByLabelText('Longitude'), '121')
    await user.click(screen.getByRole('button', { name: 'Place pin' }))

    expect(onChange).not.toHaveBeenCalled()
    expect(screen.getByText('Latitude must be between -90 and 90.')).toBeInTheDocument()
  })
})
