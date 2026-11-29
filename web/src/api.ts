export type Decision = 'approve' | 'reject'
export type TicketStatus =
  | 'order_status'
  | 'needs_reference'
  | 'unavailable'
  | 'denied'
  | 'escalated'
  | 'pending_approval'
  | 'refunded'
  | 'rejected'
  | 'already_refunded'

export interface TraceEvent {
  operation: 'extract' | 'order_lookup' | 'policy_lookup' | 'operator_decision' | 'ledger_write'
  outcome: string
  duration_ms: number
}

export interface Ticket {
  ticket_id: string
  status: TicketStatus
  reason: string
  order_id: number | null
  order_status: string | null
  amount_paise: number | null
  policy_version: number | null
  trace: TraceEvent[]
}

export class RequestError extends Error {
  constructor(
    readonly status: number,
    readonly detail?: string,
  ) {
    super(`ResolveOps request failed (${status})`)
  }
}

async function request<T>(
  url: string,
  { token, body }: { token?: string; body?: unknown } = {},
): Promise<T> {
  const headers = new Headers()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  const response = await fetch(url, {
    headers,
    method: body === undefined ? 'GET' : 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
    signal: AbortSignal.timeout(20_000),
  })
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null)
    const detail = payload && typeof payload === 'object' && 'detail' in payload
      ? payload.detail
      : undefined
    throw new RequestError(response.status, typeof detail === 'string' ? detail : undefined)
  }
  return (await response.json()) as T
}

export const sessions = {
  create: () => request<{ access_token: string }>('/sessions', { body: {} }),
}

export const tickets = {
  run: (token: string, text: string) => request<Ticket>('/tickets', { token, body: { text } }),
  read: (token: string, id: string) => request<Ticket>(`/tickets/${encodeURIComponent(id)}`, { token }),
  decide: (token: string, id: string, decision: Decision) =>
    request<Ticket>(`/tickets/${encodeURIComponent(id)}/decision`, { token, body: { decision } }),
}
