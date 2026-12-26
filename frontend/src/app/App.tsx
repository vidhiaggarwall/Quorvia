import { useEffect, useState } from 'react'

import { fetchHealth, type HealthResponse } from '../services/api'

type ProbeState =
  | { kind: 'checking' }
  | { kind: 'online'; health: HealthResponse }
  | { kind: 'offline'; message: string }

const PILLARS = [
  {
    index: '01',
    title: 'Simulate',
    phase: 'Phase 4',
    dot: 'bg-signal-go',
    body: 'Microscopic demand and signal phases run in SUMO through TraCI, with legal transitions owned by a safety gate.',
  },
  {
    index: '02',
    title: 'Formulate',
    phase: 'Phase 5',
    dot: 'bg-signal-amber',
    body: 'A documented one-hot QUBO and Ising mapping expose candidate signal plans to QAOA on a pinned Qiskit stack.',
  },
  {
    index: '03',
    title: 'Compare',
    phase: 'Phase 6',
    dot: 'bg-quantum',
    body: 'Classical controllers and QAOA share scenarios, seeds, metrics and feasibility checks — including failed runs.',
  },
] as const

function SignalMark() {
  return (
    <svg viewBox="0 0 28 40" className="h-10 w-auto shrink-0" aria-hidden="true">
      <rect
        x="1"
        y="1"
        width="26"
        height="38"
        rx="8"
        fill="var(--color-ink-800)"
        stroke="var(--color-ink-500)"
        strokeWidth="1.5"
      />
      <circle cx="14" cy="11" r="4" fill="var(--color-signal-stop)" opacity="0.28" />
      <circle cx="14" cy="20" r="4" fill="var(--color-signal-amber)" />
      <circle cx="14" cy="29" r="4" fill="var(--color-signal-go)" opacity="0.35" />
    </svg>
  )
}

function ApiStatus({ probe }: { probe: ProbeState }) {
  return (
    <div
      className="flex min-w-0 max-w-[17rem] items-center justify-end gap-2.5 font-mono text-[11px] uppercase tracking-[0.14em] text-mute-400"
      role="status"
      aria-live="polite"
    >
      <span
        className={
          probe.kind === 'online'
            ? 'h-2 w-2 shrink-0 rounded-full bg-signal-go'
            : probe.kind === 'offline'
              ? 'h-2 w-2 shrink-0 rounded-full bg-signal-stop'
              : 'h-2 w-2 shrink-0 animate-pulse rounded-full bg-signal-amber'
        }
        aria-hidden="true"
      />
      {probe.kind === 'checking' && <span>Checking API</span>}
      {probe.kind === 'online' && (
        <span className="truncate">API online · v{probe.health.version}</span>
      )}
      {probe.kind === 'offline' && (
        <>
          <span className="shrink-0">API offline</span>
          <span className="sr-only">{probe.message}</span>
        </>
      )}
    </div>
  )
}

function IntersectionFrame() {
  return (
    <figure className="relative">
      <div
        className="overflow-hidden rounded-2xl border border-ink-600 bg-ink-900"
        role="img"
        aria-label="Illustrative diagram of a four-approach intersection with a two-phase signal head. This is not simulation data."
      >
        <div className="flex items-center justify-between border-b border-ink-700 px-5 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-mute-400">
          <span>Signal study frame</span>
          <span className="text-signal-amber">Illustrative</span>
        </div>

        <div className="grid gap-5 p-5 sm:grid-cols-[1fr_auto]">
          <svg viewBox="0 0 360 240" className="h-auto w-full" aria-hidden="true">
            <defs>
              <pattern id="draft-grid" width="24" height="24" patternUnits="userSpaceOnUse">
                <path
                  d="M 24 0 L 0 0 0 24"
                  fill="none"
                  stroke="var(--color-ink-600)"
                  strokeWidth="0.6"
                />
              </pattern>
            </defs>
            <rect width="360" height="240" fill="var(--color-ink-950)" />
            <rect width="360" height="240" fill="url(#draft-grid)" />

            {/* Two crossing carriageways */}
            <rect x="152" y="0" width="56" height="240" fill="var(--color-ink-700)" />
            <rect x="0" y="92" width="360" height="56" fill="var(--color-ink-700)" />
            <line
              x1="180"
              y1="0"
              x2="180"
              y2="92"
              stroke="var(--color-mute-400)"
              strokeWidth="1"
              strokeDasharray="6 6"
              opacity="0.45"
            />
            <line
              x1="180"
              y1="148"
              x2="180"
              y2="240"
              stroke="var(--color-mute-400)"
              strokeWidth="1"
              strokeDasharray="6 6"
              opacity="0.45"
            />
            <line
              x1="0"
              y1="120"
              x2="152"
              y2="120"
              stroke="var(--color-mute-400)"
              strokeWidth="1"
              strokeDasharray="6 6"
              opacity="0.45"
            />
            <line
              x1="208"
              y1="120"
              x2="360"
              y2="120"
              stroke="var(--color-mute-400)"
              strokeWidth="1"
              strokeDasharray="6 6"
              opacity="0.45"
            />

            {/* Stop bars for the north-south green */}
            <line
              x1="180"
              y1="152"
              x2="208"
              y2="152"
              stroke="var(--color-signal-amber)"
              strokeWidth="3"
            />
            <line
              x1="152"
              y1="88"
              x2="180"
              y2="88"
              stroke="var(--color-signal-amber)"
              strokeWidth="3"
            />

            {/* Conflict paddings on the east-west approaches */}
            <line
              x1="148"
              y1="92"
              x2="148"
              y2="112"
              stroke="var(--color-signal-stop)"
              strokeWidth="2"
              strokeDasharray="3 4"
              opacity="0.75"
            />
            <line
              x1="212"
              y1="128"
              x2="212"
              y2="148"
              stroke="var(--color-signal-stop)"
              strokeWidth="2"
              strokeDasharray="3 4"
              opacity="0.75"
            />

            <g
              fill="var(--color-mute-400)"
              fontFamily="IBM Plex Mono, monospace"
              fontSize="10"
              letterSpacing="1.5"
            >
              <text x="168" y="22">
                N
              </text>
              <text x="168" y="230">
                S
              </text>
              <text x="30" y="80">
                W
              </text>
              <text x="310" y="80">
                E
              </text>
            </g>
          </svg>

          <div className="flex flex-row items-center justify-between gap-4 rounded-xl border border-ink-700 bg-ink-950 px-4 py-4 sm:flex-col">
            <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-mute-400">
              NS · A
            </span>
            <div className="flex gap-3 rounded-full border border-ink-600 bg-ink-900 p-2 sm:flex-col">
              <span className="h-7 w-7 rounded-full bg-signal-stop/25 ring-1 ring-signal-stop/40" />
              <span className="h-7 w-7 rounded-full bg-signal-amber/20 ring-1 ring-signal-amber/40" />
              <span className="h-7 w-7 rounded-full bg-signal-go ring-2 ring-signal-go/30" />
            </div>
            <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-signal-go">
              Green
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-ink-700 px-5 py-3 font-mono text-[10px] uppercase tracking-[0.16em] text-mute-400">
          <span>Simulation only</span>
          <span>Safety gate required before apply</span>
        </div>
      </div>
      <figcaption className="mt-3 font-mono text-[10px] uppercase tracking-[0.16em] text-mute-400">
        Fig. 01 — Schematic geometry, not a simulation result.
      </figcaption>
    </figure>
  )
}

function App() {
  const [probe, setProbe] = useState<ProbeState>({ kind: 'checking' })

  useEffect(() => {
    const controller = new AbortController()

    fetchHealth(controller.signal)
      .then((health) => {
        setProbe({ kind: 'online', health })
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return
        }
        const message = error instanceof Error ? error.message : 'Unexpected network error'
        setProbe({ kind: 'offline', message })
      })

    return () => {
      controller.abort()
    }
  }, [])

  return (
    <div className="relative min-h-dvh overflow-hidden bg-ink-950 text-bone-100">
      <div
        className="blueprint-grid pointer-events-none absolute inset-x-0 top-0 h-[38rem]"
        aria-hidden="true"
      />

      <div className="relative mx-auto flex min-h-dvh w-full max-w-6xl flex-col px-5 sm:px-8">
        <header className="flex items-center justify-between gap-6 border-b border-ink-700 py-6">
          <a
            href="/"
            className="flex items-center gap-3 rounded-lg text-bone-50"
            aria-label="Quorvia home"
          >
            <SignalMark />
            <span className="flex flex-col leading-none">
              <span className="text-xl font-semibold tracking-[-0.02em]">Quorvia</span>
              <span className="mt-1 font-mono text-[10px] uppercase tracking-[0.22em] text-mute-400">
                Signal research
              </span>
            </span>
          </a>
          <ApiStatus probe={probe} />
        </header>

        <main className="flex-1">
          <section className="grid items-center gap-12 py-14 lg:grid-cols-[1.1fr_0.9fr] lg:py-20">
            <div>
              <p className="mb-6 inline-flex items-center gap-2 rounded-full border border-ink-600 bg-ink-900/70 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.18em] text-mute-400">
                <span className="h-1.5 w-1.5 rounded-full bg-signal-amber" aria-hidden="true" />
                Research platform · Phase 01 foundation
              </p>
              <h1 className="max-w-2xl text-[clamp(2.9rem,7.4vw,5.4rem)] font-semibold leading-[0.93] tracking-[-0.045em] text-bone-50">
                Traffic signals,{' '}
                <span className="underline decoration-signal-amber decoration-[0.08em] underline-offset-[0.14em]">
                  tested
                </span>{' '}
                in the open.
              </h1>
              <p className="mt-7 max-w-xl text-lg leading-relaxed text-bone-300">
                Quorvia is a reproducible research platform for comparing classical traffic-signal
                controllers with a QAOA-based hybrid approach on the same roads, demand and safety
                checks.
              </p>
              <p className="mt-5 max-w-xl border-l-2 border-signal-amber/70 pl-4 text-sm leading-relaxed text-mute-400">
                Simulation research prototype. No live traffic connections, no quantum-advantage
                claims, and every reported number will trace to a persisted run.
              </p>
            </div>

            <IntersectionFrame />
          </section>

          <section aria-labelledby="pillars-heading" className="pb-16">
            <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-mute-400">
                  Research spine
                </p>
                <h2
                  id="pillars-heading"
                  className="mt-2 text-2xl font-semibold tracking-[-0.025em] text-bone-50"
                >
                  Built in measured phases
                </h2>
              </div>
              <p className="max-w-sm text-sm text-mute-400">
                The full control centre arrives in Phase 8. These are the three pillars already
                sequenced in the implementation plan.
              </p>
            </div>

            <ul className="grid gap-px overflow-hidden rounded-2xl border border-ink-600 bg-ink-600 sm:grid-cols-3">
              {PILLARS.map((pillar) => (
                <li key={pillar.index} className="bg-ink-900 p-6">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] tracking-[0.18em] text-mute-400">
                      {pillar.index}
                    </span>
                    <span className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-mute-400">
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${pillar.dot}`}
                        aria-hidden="true"
                      />
                      {pillar.phase}
                    </span>
                  </div>
                  <h3 className="mt-5 text-xl font-semibold tracking-[-0.02em] text-bone-50">
                    {pillar.title}
                  </h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-bone-300">{pillar.body}</p>
                </li>
              ))}
            </ul>
          </section>
        </main>

        <footer className="flex flex-col justify-between gap-2 border-t border-ink-700 py-6 font-mono text-[10px] uppercase tracking-[0.16em] text-mute-400 sm:flex-row sm:items-center">
          <span>Quorvia · Simulation research prototype</span>
          <span>No live infrastructure · No fabricated results</span>
        </footer>
      </div>
    </div>
  )
}

export default App
