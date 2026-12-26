#!/usr/bin/env node

/**
 * Starts the Quorvia backend and frontend as one development session.
 *
 * Why a small orchestrator instead of a shell `&&` or background `&`:
 * Windows PowerShell blocks npm.ps1, the Python launcher varies by machine,
 * and `&` leaves orphan servers behind after Ctrl+C. This runner picks a
 * working interpreter/npm entry point, prefixes both log streams, and tears
 * down both children when either one exits or the user interrupts.
 */

import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import net from 'node:net'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const BACKEND_DIR = path.join(ROOT_DIR, 'backend')
const FRONTEND_DIR = path.join(ROOT_DIR, 'frontend')

const DEFAULT_BACKEND_PORT = 8000
const DEFAULT_FRONTEND_PORT = 5173
const HEALTH_TIMEOUT_MS = 15000
const FORCE_KILL_DELAY_MS = 3000

const USE_COLOR = Boolean(process.stdout.isTTY)
const CYAN = USE_COLOR ? '\u001b[36m' : ''
const AMBER = USE_COLOR ? '\u001b[33m' : ''
const RESET = USE_COLOR ? '\u001b[0m' : ''

const children = []
let shuttingDown = false

function log(message, isWarning = false) {
  const stream = isWarning ? process.stderr : process.stdout
  stream.write(`[dev] ${message}\n`)
}

function readPort(envName, fallback) {
  const raw = process.env[envName]
  if (raw === undefined || raw.trim() === '') {
    return fallback
  }
  const parsed = Number(raw)
  if (!Number.isInteger(parsed) || parsed < 1 || parsed > 65535) {
    throw new Error(`${envName} must be an integer between 1 and 65535, got ${raw}`)
  }
  return parsed
}

function findBackendCommand() {
  if (process.env.QUORVIA_PYTHON) {
    return { command: process.env.QUORVIA_PYTHON, args: [] }
  }

  const venvPython =
    process.platform === 'win32'
      ? path.join(BACKEND_DIR, '.venv', 'Scripts', 'python.exe')
      : path.join(BACKEND_DIR, '.venv', 'bin', 'python')

  if (existsSync(venvPython)) {
    return { command: venvPython, args: [] }
  }

  // Bare `python` can open the Microsoft Store alias on Windows; `py -3` is
  // the dependable launcher when no project venv has been created yet.
  if (process.platform === 'win32') {
    return { command: 'py', args: ['-3'] }
  }
  return { command: 'python3', args: [] }
}

function verifyBackendDependencies(backendCommand) {
  const probe = spawnSync(
    backendCommand.command,
    [...backendCommand.args, '-c', 'import fastapi, uvicorn'],
    { cwd: BACKEND_DIR, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] },
  )

  if (probe.status !== 0) {
    const setup =
      process.platform === 'win32'
        ? 'cd backend && py -m venv .venv && .venv\\Scripts\\python.exe -m pip install -e ".[dev]"'
        : 'cd backend && python3 -m venv .venv && .venv/bin/python -m pip install -e ".[dev]"'
    throw new Error(
      `Backend dependencies are not importable from ${backendCommand.command}. ` +
        `Set QUORVIA_PYTHON to a prepared interpreter, or run: ${setup}`,
    )
  }
}

function findFrontendCommand() {
  // When launched with `npm run dev`, npm_execpath points straight at the npm
  // CLI JavaScript file, so we can avoid Windows .cmd shell quoting entirely.
  const npmCli = process.env.npm_execpath
  if (npmCli && /\.(c|m)?js$/.test(npmCli)) {
    return { command: process.execPath, args: [npmCli, 'run', 'dev'] }
  }

  if (process.platform === 'win32') {
    return { command: 'cmd.exe', args: ['/d', '/s', '/c', 'npm.cmd run dev'] }
  }
  return { command: 'npm', args: ['run', 'dev'] }
}

function isPortOpen(port) {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host: '127.0.0.1', port })
    let settled = false

    const finish = (open) => {
      if (settled) {
        return
      }
      settled = true
      socket.destroy()
      resolve(open)
    }

    socket.setTimeout(400)
    socket.once('connect', () => finish(true))
    socket.once('timeout', () => finish(false))
    socket.once('error', () => finish(false))
  })
}

function writePrefixedLine(label, color, line) {
  const prefix = `${color}[${label}]${RESET} `
  process.stdout.write(line.length > 0 ? `${prefix}${line}\n` : `${prefix}\n`)
}

function pipePrefixed(stream, label, color) {
  let buffer = ''
  stream.setEncoding('utf8')

  stream.on('data', (chunk) => {
    buffer += chunk
    const lines = buffer.split(/\r?\n/)
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      writePrefixedLine(label, color, line)
    }
  })

  stream.on('end', () => {
    if (buffer.length > 0) {
      writePrefixedLine(label, color, buffer)
    }
  })
}

function isAlive(child) {
  return child.exitCode === null && child.signalCode === null
}

function startProcess({ label, color, command, args, cwd, env }) {
  log(`starting ${label}: ${command} ${args.join(' ')}`)

  const child = spawn(command, args, {
    cwd,
    env,
    stdio: ['ignore', 'pipe', 'pipe'],
    shell: false,
  })
  children.push(child)

  pipePrefixed(child.stdout, label, color)
  pipePrefixed(child.stderr, label, color)

  child.on('error', (error) => {
    if (!shuttingDown) {
      log(`${label} could not start: ${error.message}`, true)
      shutdown(1)
    }
  })

  child.on('exit', (code, signal) => {
    if (!shuttingDown) {
      const reason = signal ? `signal ${signal}` : `exit code ${code ?? 1}`
      log(`${label} stopped unexpectedly (${reason}); stopping the other process`, true)
      shutdown(code ?? 1)
    }
  })

  return child
}

function shutdown(exitCode = 0) {
  if (shuttingDown) {
    return
  }
  shuttingDown = true
  log('shutting down backend and frontend')

  for (const child of children) {
    if (isAlive(child)) {
      child.kill('SIGTERM')
    }
  }

  const forceKillTimer = setTimeout(() => {
    for (const child of children) {
      if (isAlive(child)) {
        child.kill('SIGKILL')
      }
    }
    process.exit(exitCode)
  }, FORCE_KILL_DELAY_MS)

  const checkAllClosed = () => {
    if (children.every((child) => !isAlive(child))) {
      clearTimeout(forceKillTimer)
      process.exit(exitCode)
    }
  }

  for (const child of children) {
    child.once('close', checkAllClosed)
  }
  checkAllClosed()
}

async function waitForBackendHealth(port, backendChild) {
  const url = `http://127.0.0.1:${port}/api/v1/health`
  const deadline = Date.now() + HEALTH_TIMEOUT_MS

  while (Date.now() < deadline) {
    if (!isAlive(backendChild)) {
      return
    }
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(700) })
      if (response.ok) {
        log(`backend ready at ${url}`)
        return
      }
    } catch {
      // A refused connection is normal while Uvicorn is still booting.
    }
    await new Promise((resolve) => setTimeout(resolve, 300))
  }

  log(`backend health was not confirmed within ${HEALTH_TIMEOUT_MS} ms; check [backend] logs`, true)
}

async function main() {
  const backendPort = readPort('BACKEND_PORT', DEFAULT_BACKEND_PORT)
  const frontendPort = readPort('FRONTEND_PORT', DEFAULT_FRONTEND_PORT)

  if (await isPortOpen(backendPort)) {
    throw new Error(
      `Backend port ${backendPort} is already in use. Stop it or set BACKEND_PORT to another port.`,
    )
  }
  if (await isPortOpen(frontendPort)) {
    throw new Error(
      `Frontend port ${frontendPort} is already in use. Stop it or set FRONTEND_PORT to another port.`,
    )
  }

  const backendCommand = findBackendCommand()
  verifyBackendDependencies(backendCommand)
  const frontendCommand = findFrontendCommand()

  const devEnv = {
    ...process.env,
    QUORVIA_ENVIRONMENT: process.env.QUORVIA_ENVIRONMENT ?? 'development',
    QUORVIA_CORS_ORIGINS:
      process.env.QUORVIA_CORS_ORIGINS ??
      `http://localhost:${frontendPort},http://127.0.0.1:${frontendPort}`,
    QUORVIA_BACKEND_URL: `http://127.0.0.1:${backendPort}`,
    VITE_API_BASE_URL: process.env.VITE_API_BASE_URL ?? '/api',
  }

  const backend = startProcess({
    label: 'backend',
    color: CYAN,
    command: backendCommand.command,
    args: [
      ...backendCommand.args,
      '-m',
      'uvicorn',
      'app.main:app',
      '--reload',
      '--host',
      '127.0.0.1',
      '--port',
      String(backendPort),
      '--reload-dir',
      'app',
    ],
    cwd: BACKEND_DIR,
    env: devEnv,
  })

  startProcess({
    label: 'frontend',
    color: AMBER,
    command: frontendCommand.command,
    args: frontendCommand.args,
    cwd: FRONTEND_DIR,
    env: devEnv,
  })

  log(`frontend: http://localhost:${frontendPort} | api: http://127.0.0.1:${backendPort}/api/v1/health`)
  await waitForBackendHealth(backendPort, backend)
}

process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))

main().catch((error) => {
  const message = error instanceof Error ? error.message : String(error)
  log(message, true)
  process.exitCode = 1
})
