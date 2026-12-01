# ResolveOps Agent

[**Try the live console**](https://resolveops-agent.vercel.app/) · [Evaluation](docs/evaluation.md#results) · [Deployment](docs/deployment.md)

Support teams need order context and policy checks before deciding whether a
refund is appropriate. ResolveOps turns that investigation into an auditable
decision. The console shows the order, policy, and operations behind the result.
An eligible refund requires operator approval before a simulated ledger entry
is recorded.

The public demo uses four preset tickets. Groq-powered free-text intake is
evaluated separately and is not enabled in the public console.

## Try the workflow

Open the [demo](https://resolveops-agent.vercel.app/), select **Refund review**,
and click **Run ticket**. Inspect the receipt and trace, then approve or reject.
Use **New demo** to try the other decision in a fresh session. Other presets
cover delivery status, policy denial, and escalation. All data and refunds are
synthetic.

![Live console showing an eligible refund paused for operator approval](docs/console-preview.webp)

<details>
<summary>See the recorded refund and ledger trace</summary>

![Live console showing a recorded mock refund with approval and ledger steps in the trace](docs/console-refund-recorded.webp)

</details>

## How it works

```mermaid
flowchart LR
    UI[React console] --> API[FastAPI session boundary]
    API --> G[LangGraph triage]
    G --> P[Scoped order lookup and policy]
    P --> R[Receipt and trace]
    P --> A[Durable approval checkpoint]
    A --> W[Operator decision and revalidation]
    W --> L[Mock ledger]
```

- **The application owns the policy.** Hosted intake extracts intent and order
  references. Parameterized queries scope reads to the authenticated demo
  session, deterministic rules decide refund eligibility and amount, and an
  operator authorizes the simulated write.
- **Approval survives a restart.** PostgreSQL stores the checkpoint. The API
  revalidates current order evidence on approval. The checkpoint and ledger
  write commit together. Row locking and a uniqueness constraint protect
  against concurrent decisions and duplicate refunds.
- **The trace explains the decision.** It shows operations, outcomes, and
  timings without storing raw ticket text in the workflow trace.

The React and TypeScript console and FastAPI API share one Vercel origin. Neon
PostgreSQL stores workflow state. Docker Compose runs the same workflow locally.

## Evaluation

| Intake mode | Cases passed | What it measures |
| --- | ---: | --- |
| Rules baseline | 23/36 | Preset grammar on the paired synthetic set |
| Groq GPT-OSS 20B | 32/36 | Hosted intake on the same cases |
| Offline replay | 40/40 | Workflow behavior with labeled intake and mocked failures |

On the 12 natural-language cases, the hosted model passed 11 and the rules
baseline passed 2. Across the evaluated sessions, there were zero unauthorized
writes or detected scope violations. The hosted model still proposed two
refunds that should have escalated. Neither reached the ledger.
See the [scorecard](docs/evaluation.md) for the test set, latency, and
reproduction commands.

## Run locally

```sh
docker compose up --build --wait
```

Open [localhost:8000](http://localhost:8000). To run the database-independent
backend tests in a Python 3.11 virtual environment:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -m "not postgres"
```

CI also runs PostgreSQL integration checks, offline replay, and Playwright
browser flows. See the [CI workflow](.github/workflows/foundation.yml),
[refund policy](docs/refund-policy.md), and [deployment runbook](docs/deployment.md).
