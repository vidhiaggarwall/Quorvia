import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from './App'

const HEALTHY_PAYLOAD = {
  status: 'ok',
  service: 'Quorvia API',
  version: '0.1.0',
  environment: 'test',
} as const

function healthyResponse(): Response {
  return {
    ok: true,
    status: 200,
    json: async () => HEALTHY_PAYLOAD,
  } as Response
}

describe('App boot page', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders the research identity and honesty copy while the probe is pending', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => new Promise<Response>(() => undefined)),
    )

    render(<App />)

    expect(
      screen.getByRole('heading', {
        level: 1,
        name: /traffic signals, tested in the open/i,
      }),
    ).toBeInTheDocument()
    expect(screen.getAllByText(/simulation research prototype/i)).toHaveLength(2)
    expect(screen.getByText(/no quantum-advantage claims/i)).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: /illustrative diagram of a four-approach intersection/i }),
    ).toBeInTheDocument()
    expect(screen.getByText(/checking api/i)).toBeInTheDocument()
  })

  it('reports the live API health payload after a successful probe', async () => {
    const fetchMock = vi.fn<typeof fetch>()
    fetchMock.mockResolvedValue(healthyResponse())
    vi.stubGlobal('fetch', fetchMock)

    render(<App />)

    expect(await screen.findByText(/api online/i)).toBeInTheDocument()
    expect(screen.getByText(/v0\.1\.0/)).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0]?.[0]).toEqual(expect.stringContaining('/v1/health'))
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({
      method: 'GET',
      credentials: 'omit',
      cache: 'no-store',
    })
  })

  it('shows an offline state when the API request rejects', async () => {
    const fetchMock = vi.fn<typeof fetch>()
    fetchMock.mockRejectedValue(new Error('connection refused'))
    vi.stubGlobal('fetch', fetchMock)

    render(<App />)

    expect(await screen.findByText(/api offline/i)).toBeInTheDocument()
    expect(screen.getByText('connection refused')).toBeInTheDocument()
  })

  it('rejects an unexpected health payload instead of trusting it', async () => {
    const fetchMock = vi.fn<typeof fetch>()
    fetchMock.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ status: 'ok', version: 42 }),
    } as unknown as Response)
    vi.stubGlobal('fetch', fetchMock)

    render(<App />)

    expect(await screen.findByText(/api offline/i)).toBeInTheDocument()
    expect(screen.getByText(/unexpected payload/i)).toBeInTheDocument()
  })

  it('reports the HTTP status when the API answers with an error', async () => {
    const fetchMock = vi.fn<typeof fetch>()
    fetchMock.mockResolvedValue({
      ok: false,
      status: 503,
      json: async () => ({}),
    } as Response)
    vi.stubGlobal('fetch', fetchMock)

    render(<App />)

    expect(await screen.findByText(/api offline/i)).toBeInTheDocument()
    expect(screen.getByText(/http 503/i)).toBeInTheDocument()
  })
})
