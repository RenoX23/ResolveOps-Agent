# Support and refund policy

The v1 sandbox covers order status and whole-order refunds for one fictional
store. A refund is a write to a simulated ledger in the visitor's own session.

## Policy v1

Use the order's verified state and a server clock. Store prices in integer paise.

| Case | Expected outcome |
| --- | --- |
| In-scope order status request | Return the stored status with the order reference |
| Missing order reference | Ask for the reference before retrieving an order |
| Unknown or out-of-scope order | Return the same unavailable result without disclosing ownership |
| Paid order delivered between now and 14 elapsed days ago, inclusive | Propose a refund for the full paid amount if no refund was recorded |
| Delivered over 14 elapsed days ago | Deny the refund and explain the window |
| Unpaid order | Deny the refund |
| Paid order with no delivery yet | Escalate for manual review |
| Missing, inconsistent, or future delivery evidence | Escalate without proposing a refund |
| Refund already recorded | Report the existing outcome without creating a second entry |

Evaluate the time boundary in UTC at full timestamp precision. If the paid amount
or delivery evidence is inconsistent, escalate. The supplied amount, timestamps,
and policy version come from trusted application data.

For refund requests, resolve the order reference and its scope first. Then
check for an existing refund, invalid evidence, an unpaid order, and an
undelivered paid order, in that order. Apply the delivery window only if none
of those checks resolves the request.

For example, at 2026-01-21 00:00:00 UTC a paid order delivered at
2026-01-07 00:00:00 UTC is within the window. At the same evaluation time,
a delivery one microsecond earlier is outside it.

## Workflow boundaries

Demo sessions may use the same read-only synthetic customer fixtures. Each
session sees refund records only for that session. Order lookup requires a
server-established session ID. The database enforces one full-amount ledger
entry per order per session and checks that the order and session belong to
the same customer.

FastAPI establishes the demo session and customer context. A bounded LangGraph
workflow extracts intent, invokes typed tools, and shows the evidence supporting
its recommendation. The deterministic policy owns eligibility and amount.

Every proposed refund pauses for a session-scoped operator decision. The write
path must check current eligibility and ownership in the same transaction that
records approval and the mock ledger entry. Rejection produces no ledger entry.
Concurrent or repeated decisions cannot produce multiple entries. The API
stores the approval checkpoint and ledger mutation in the same transaction.
It authenticates against a hashed, server-generated bearer token and uses
the resulting session ID to authorize access to the ticket before resuming.

The sandbox evaluates static order timestamps against a demo clock. Each
new session starts at the fixture reference date, and the clock advances
with real elapsed time. This keeps the demo scenarios consistent without
changing the policy window.

The release requires a live public URL with synthetic presets, visible traces,
and interactive approvals, plus a reproducible report comparing the agent with
a deterministic baseline on at least 30 labeled cases. Live model runs and
offline evaluation runs are reported separately.
