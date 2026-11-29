import { useEffect, useRef, useState } from 'react'
import { type Decision, RequestError, sessions, type Ticket, tickets } from './api'

const sessionKey = 'resolveops.workspace'
type Workspace = { token: string; ticketId?: string }
type Activity = 'restoring' | 'running' | 'approving' | 'rejecting' | null

function restore(): Workspace | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null') as Workspace | null
    return value && typeof value.token === 'string' ? value : null
  } catch {
    return null
  }
}

function remember(value: Workspace | null) {
  try {
    if (value) sessionStorage.setItem(sessionKey, JSON.stringify(value))
    else sessionStorage.removeItem(sessionKey)
  } catch {
    // The workflow remains usable in memory when browser storage is restricted.
  }
}

function explain(error: unknown) {
  if (error instanceof RequestError && error.status === 429) {
    return error.detail === 'demo_session_limit'
      ? 'This demo session reached its limit. Start a new demo to continue.'
      : 'The demo is busy. Try again in a minute.'
  }
  return 'ResolveOps could not reach the demo service. Please try again.'
}

export function useWorkspace() {
  const [workspace, setWorkspace] = useState(restore)
  const [ticket, setTicket] = useState<Ticket | null>(null)
  const [activity, setActivity] = useState<Activity>(() => (restore()?.ticketId ? 'restoring' : null))
  const [problem, setProblem] = useState('')
  const [uncertain, setUncertain] = useState(false)
  const lock = useRef(false)
  const initial = useRef(workspace)
  const heading = useRef<HTMLHeadingElement>(null)
  const focusResult = useRef(false)

  function save(value: Workspace | null) {
    setWorkspace(value)
    remember(value)
  }

  function expire() {
    save(null)
    setTicket(null)
    setUncertain(false)
    setProblem('This demo session expired. Run a ticket to open a new session.')
  }

  useEffect(() => {
    const previous = initial.current
    if (!previous?.ticketId) return
    let active = true
    tickets.read(previous.token, previous.ticketId).then(
      (value) => { if (active) setTicket(value) },
      (error: unknown) => {
        if (!active) return
        if (error instanceof RequestError && error.status === 401) {
          remember(null)
          setWorkspace(null)
          setProblem('This demo session expired. Run a ticket to open a new session.')
        } else if (error instanceof RequestError && error.status === 404) {
          const current = { token: previous.token }
          remember(current)
          setWorkspace(current)
          setProblem('That ticket is unavailable. Run a new ticket to continue.')
        } else {
          setProblem(explain(error))
          setUncertain(true)
        }
      },
    ).finally(() => { if (active) setActivity(null) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (ticket && focusResult.current) {
      focusResult.current = false
      heading.current?.focus({ preventScroll: true })
      if (window.matchMedia('(max-width: 760px)').matches) {
        heading.current?.scrollIntoView({ block: 'start' })
      }
    }
  }, [ticket])

  async function run(text: string) {
    if (lock.current || activity || ticket?.status === 'pending_approval') return
    lock.current = true
    setActivity('running')
    setProblem('')
    try {
      const token = workspace?.token ?? (await sessions.create()).access_token
      if (!workspace) save({ token })
      const next = await tickets.run(token, text)
      save({ token, ticketId: next.ticket_id })
      focusResult.current = true
      setTicket(next)
      setUncertain(false)
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) expire()
      else setProblem(explain(error))
    } finally {
      lock.current = false
      setActivity(null)
    }
  }

  async function refresh() {
    if (!workspace?.ticketId || lock.current || activity) return
    setActivity('restoring')
    lock.current = true
    setProblem('')
    try {
      setTicket(await tickets.read(workspace.token, workspace.ticketId))
      setUncertain(false)
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) expire()
      else setProblem(explain(error))
    } finally {
      lock.current = false
      setActivity(null)
    }
  }

  async function decide(choice: Decision) {
    if (!workspace || !ticket || lock.current || activity || uncertain) return
    lock.current = true
    setActivity(choice === 'approve' ? 'approving' : 'rejecting')
    setProblem('')
    try {
      const next = await tickets.decide(workspace.token, ticket.ticket_id, choice)
      focusResult.current = true
      setTicket(next)
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) {
        expire()
      } else if (error instanceof RequestError && error.status === 429) {
        setProblem(explain(error))
      } else {
        try {
          const current = await tickets.read(workspace.token, ticket.ticket_id)
          setTicket(current)
          if (current.status === 'pending_approval') {
            setUncertain(true)
            setProblem('The decision was not confirmed. Refresh the receipt before trying again.')
          } else {
            setProblem('The latest saved decision is shown below.')
          }
        } catch {
          setUncertain(true)
          setProblem('The decision was not confirmed. Refresh the receipt to see the saved state.')
        }
      }
    } finally {
      lock.current = false
      setActivity(null)
    }
  }

  function reset() {
    if (lock.current || activity) return
    save(null)
    setTicket(null)
    setProblem('')
    setUncertain(false)
  }

  return {
    ticket, activity, problem, uncertain, heading, run, decide, refresh, reset,
    hasSession: workspace !== null,
  }
}
