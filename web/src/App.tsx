import {
  Activity, BadgeCheck, BookOpen, Check, CircleAlert, ClipboardCheck, Clock3,
  FileCheck2, FileText, GitBranch, Inbox, Moon, Package, PackageCheck, RotateCcw,
  ShieldCheck, Sun, Wallet, X,
} from 'lucide-react'
import { type FormEvent, type RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { type Ticket, type TraceEvent } from './api'
import mark from './assets/mark.svg'
import parcel from './assets/parcel.webp'
import { useWorkspace } from './workspace'

const repo = 'https://github.com/RenoX23/ResolveOps-Agent'
const scorecard = `${repo}/blob/main/docs/evaluation.md#results`
const scenarios = [
  { label: 'Refund review', text: 'refund #1001', detail: 'Eligible order', Icon: Wallet },
  { label: 'Delivery status', text: 'status #1003', detail: 'Shipment in transit', Icon: Package },
  { label: 'Outside policy', text: 'refund #1002', detail: 'Window expired', Icon: ShieldCheck },
  { label: 'Escalation', text: 'refund #1003', detail: 'Delivery still pending', Icon: Activity },
] as const

const labels = {
  order_status: 'Order status found',
  needs_reference: 'Order reference needed',
  unavailable: 'Order unavailable',
  denied: 'Refund declined by policy',
  escalated: 'Needs human review',
  pending_approval: 'Refund needs approval',
  refunded: 'Mock refund recorded',
  rejected: 'Refund proposal rejected',
  already_refunded: 'Mock refund already recorded',
} satisfies Record<Ticket['status'], string>

const reasons: Record<string, string> = {
  within_window: 'Delivered within the 14-day refund window.',
  outside_window: 'The 14-day refund window has expired.',
  awaiting_delivery: 'The order is paid but still awaiting delivery. An operator needs to review it.',
  order_found: 'Tracking status was read from the order record.',
  order_unavailable: 'The order could not be found in this demo session.',
  missing_order_reference: 'The ticket needs an order reference before it can be reviewed.',
  unpaid: 'There is no payment to refund for this order.',
  operator_approved: 'Approval was saved and the simulated refund was recorded.',
  operator_rejected: 'Rejection was saved. No simulated refund was recorded.',
  refund_recorded: 'This order already has a simulated refund in this session.',
  approval_amount_changed: 'The order amount changed. The proposed refund was not recorded.',
  unsupported_ticket: 'This ticket needs a person to review it.',
  policy_unavailable: 'The refund policy could not be verified.',
  evidence_unavailable: 'The order or policy could not be verified during approval.',
  invalid_evidence: 'The evidence is incomplete or inconsistent. An operator needs to review it.',
}

const traceLabels = {
  extract: { label: 'Parse ticket', Icon: FileText },
  order_lookup: { label: 'Look up order', Icon: PackageCheck },
  policy_lookup: { label: 'Read refund policy', Icon: ShieldCheck },
  operator_decision: { label: 'Save operator decision', Icon: ClipboardCheck },
  ledger_write: { label: 'Record mock refund', Icon: Wallet },
}
const traceOutcomes: Record<string, string> = {
  parsed: 'Parsed',
  found: 'Found',
  unavailable: 'Unavailable',
  approve: 'Approved',
  reject: 'Rejected',
  recorded: 'Recorded',
  already_recorded: 'Already recorded',
}
const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })

type Theme = 'light' | 'dark'
function currentTheme(): Theme {
  try { return localStorage.getItem('resolveops.theme') === 'dark' ? 'dark' : 'light' }
  catch { return 'light' }
}

function Receipt({
  ticket, heading, activity, uncertain, decide,
}: {
  ticket: Ticket | null
  heading: RefObject<HTMLHeadingElement | null>
  activity: ReturnType<typeof useWorkspace>['activity']
  uncertain: boolean
  decide: ReturnType<typeof useWorkspace>['decide']
}) {
  const pending = ticket?.status === 'pending_approval'
  const needsAttention = Boolean(ticket && ['denied', 'escalated', 'needs_reference', 'unavailable', 'rejected'].includes(ticket.status))
  const loading = activity === 'running' || activity === 'restoring'

  return (
    <section aria-labelledby="receipt-heading" className="card receipt" aria-busy={Boolean(activity)}>
      <div className="section-heading">
        <span className="section-icon"><FileCheck2 size={19} /></span>
        <h2 id="receipt-heading">Decision receipt</h2>
        {ticket && (
          <span className={`badge ${pending || needsAttention ? 'attention' : 'verified'}`}>
            {pending ? <Clock3 size={14} /> : needsAttention ? <CircleAlert size={14} /> : <Check size={14} />}
            {pending ? 'Pending approval' : needsAttention ? 'Review outcome' : 'Recorded outcome'}
          </span>
        )}
      </div>

      {ticket ? (
        <div className="receipt-body appear" key={ticket.ticket_id}>
          <h3 ref={heading} tabIndex={-1}>{labels[ticket.status]}</h3>
          {(ticket.order_id !== null || ticket.amount_paise !== null) && (
            <div className="receipt-facts">
              {ticket.order_id !== null && <span className="order-chip">Order #{ticket.order_id}</span>}
              {ticket.amount_paise !== null && <strong className="amount">{currency.format(ticket.amount_paise / 100)}</strong>}
              {ticket.order_status && <span className="order-status">{ticket.order_status}</span>}
            </div>
          )}
          <p className="reason">{reasons[ticket.reason] ?? 'The workflow returned this outcome for the selected ticket.'}</p>
          {ticket.policy_version !== null && (
            <a className="policy-link" href={`${repo}/blob/main/docs/refund-policy.md`}>Refund policy v{ticket.policy_version}</a>
          )}
          {pending && (
            <div className="decision-actions">
              <button className="button primary" disabled={Boolean(activity) || uncertain} onClick={() => void decide('approve')}>
                <Check size={18} /> {activity === 'approving' ? 'Saving approval…' : 'Approve mock refund'}
              </button>
              <button className="button outline" disabled={Boolean(activity) || uncertain} onClick={() => void decide('reject')}>
                <X size={18} /> {activity === 'rejecting' ? 'Saving rejection…' : 'Reject'}
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="empty-receipt">
          <span className="empty-icon"><Inbox size={28} strokeWidth={1.4} /></span>
          <h3>{loading ? 'Checking the ticket…' : 'Ready for a ticket'}</h3>
          <p>{loading ? 'The receipt will appear when the service responds.' : 'Run a scenario to see the order evidence, policy result, and any decision you need to make.'}</p>
        </div>
      )}
    </section>
  )
}

function Trace({ events }: { events: TraceEvent[] }) {
  return (
    <section className="card trace" aria-labelledby="trace-heading">
      <div className="section-heading">
        <span className="section-icon"><Activity size={19} /></span>
        <h2 id="trace-heading">Workflow trace</h2>
        {events.length > 0 && <span className="event-count">{events.length} events</span>}
      </div>
      {events.length ? (
        <ol className="trace-list">
          {events.map(({ operation, outcome, duration_ms }, position) => {
            const { label, Icon } = traceLabels[operation]
            return (
              <li key={`${operation}-${position}`}>
                <span className="step-icon"><Icon size={17} strokeWidth={1.8} /></span>
                <span className="step-title">{label}</span>
                <span className="step-outcome">{traceOutcomes[outcome] ?? 'Needs review'}</span>
                <span className="step-time">{duration_ms.toFixed(2)} ms</span>
              </li>
            )
          })}
        </ol>
      ) : <p className="trace-empty">Recorded operations will appear here after a ticket runs.</p>}
    </section>
  )
}

export function App() {
  const [theme, setTheme] = useState<Theme>(currentTheme)
  const [selection, setSelection] = useState(0)
  const [section, setSection] = useState(() => location.hash === '#evidence' ? 'evidence' : 'console')
  const { ticket, activity, problem, uncertain, heading, run, decide, refresh, reset, hasSession } = useWorkspace()
  const scenario = scenarios[selection] ?? scenarios[0]
  const pending = ticket?.status === 'pending_approval'
  const runButton = useRef<HTMLButtonElement>(null)
  const focusAfterReset = useRef(false)

  useLayoutEffect(() => {
    if (!hasSession && focusAfterReset.current) {
      focusAfterReset.current = false
      runButton.current?.focus()
    }
  }, [hasSession])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('resolveops.theme', theme) } catch { /* Optional preference. */ }
  }, [theme])

  useEffect(() => {
    const sync = () => setSection(location.hash === '#evidence' ? 'evidence' : 'console')
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(scenario.text)
  }

  return (
    <div className="app-shell">
      <a className="skip" href="#console">Skip to the console</a>
      <aside className="rail">
        <a className="brand" href="#console"><img className="brand-mark" src={mark} alt="" />ResolveOps</a>
        <nav className="navigation" aria-label="Workspace">
          <a href="#console" aria-current={section === 'console' ? 'location' : undefined}><Inbox size={19} /> Console</a>
          <a href="#evidence" aria-current={section === 'evidence' ? 'location' : undefined}><BookOpen size={19} /> Evidence</a>
          <a href={repo}><GitBranch size={19} /> GitHub</a>
        </nav>
        <div className="rail-note"><BadgeCheck size={18} /> Demo workspace</div>
      </aside>

      <main id="console" className="canvas">
        <header className="masthead">
          <div>
            <h1>Support Console</h1>
            <p>Run a support ticket, check the policy, and review the decision.</p>
          </div>
          <div className="utilities">
            <span className="demo-label"><span aria-hidden="true" /> Synthetic data</span>
            {hasSession && (
              <button
                type="button"
                className="button outline reset-demo"
                disabled={Boolean(activity)}
                onClick={() => {
                  focusAfterReset.current = true
                  reset()
                  setSelection(0)
                }}
              >
                <RotateCcw size={16} /> New demo
              </button>
            )}
            <button
              className="theme-toggle"
              type="button"
              aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
              onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}
            >
              <span className={theme === 'light' ? 'selected' : ''}><Sun size={18} /></span>
              <span className={theme === 'dark' ? 'selected' : ''}><Moon size={17} /></span>
            </button>
          </div>
        </header>

        {problem && (
          <div className="notice" role="status">
            <CircleAlert size={20} /><span>{problem}</span>
            {uncertain && <button className="button outline" onClick={() => void refresh()} disabled={Boolean(activity)}><RotateCcw size={16} /> Refresh receipt</button>}
          </div>
        )}

        <p className="sr-only" aria-live="polite">
          {activity === 'running' ? 'Running ticket.' : ticket && !activity ? labels[ticket.status] : ''}
        </p>

        <div className="workbench">
          <section className="card simulator" aria-labelledby="simulator-heading">
            <div className="section-heading">
              <span className="section-icon"><Inbox size={19} /></span>
              <h2 id="simulator-heading">Ticket simulator</h2>
            </div>
            <form onSubmit={submit}>
              <fieldset className="scenarios">
                <legend>Choose a scenario</legend>
                {scenarios.map(({ label, detail, Icon }, index) => (
                  <label className="scenario" key={label}>
                    <input name="scenario" type="radio" checked={index === selection} onChange={() => setSelection(index)} />
                    <span className="choice-indicator" />
                    <Icon size={18} strokeWidth={1.7} />
                    <span className="scenario-label">{label}</span>
                    <span className="scenario-detail">{detail}</span>
                  </label>
                ))}
              </fieldset>
              <div className="ticket-preview"><span>Ticket text</span><code>{scenario.text}</code></div>
              <button
                ref={runButton}
                className={`button run ${pending ? 'secondary' : 'primary'}`}
                disabled={Boolean(activity) || pending}
                aria-describedby={pending ? 'pending-guidance' : undefined}
              >
                {activity === 'running' ? 'Running ticket…' : 'Run ticket'}
              </button>
              {pending && <p id="pending-guidance" className="pending-guidance">Decide this refund before running another ticket.</p>}
            </form>
            <div className="parcel-scene"><img src={parcel} alt="" width="720" height="360" /></div>
          </section>

          <div className="review">
            <Receipt ticket={ticket} heading={heading} activity={activity} uncertain={uncertain} decide={decide} />
            <Trace events={ticket?.trace ?? []} />
            <section id="evidence" className="card evidence" aria-labelledby="evidence-heading">
              <div className="section-heading">
                <span className="section-icon"><BookOpen size={18} /></span>
                <h2 id="evidence-heading">Evaluation</h2>
              </div>
              <dl>
                <div><dt>Hosted intake</dt><dd>32/36</dd></div>
                <div><dt>Rules baseline</dt><dd>23/36</dd></div>
              </dl>
              <a href={scorecard}>View scorecard</a>
            </section>
          </div>
        </div>
      </main>
    </div>
  )
}
