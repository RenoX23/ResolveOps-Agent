# ResolveOps evaluation

The [versioned scenario set](../evals/support-v1.json) uses 60 synthetic orders,
a fixed demo clock, and a new database session for each case. The paired
comparison uses 36 cases covering preset tickets, natural phrasing, follow-up
submissions, operator decisions, and account and policy boundaries. Offline
replay adds four transport and response failure cases. A follow-up is a new
ticket in the same session with the relevant details supplied again.

| Mode | Extractor | What it measures |
| --- | --- | --- |
| Baseline | Preset grammar | How far deterministic intake gets on the paired set |
| Offline replay | Labeled extractor outputs and mocked provider failures | Workflow, typed tools, policy, approval, and ledger behavior |
| Hosted | Groq GPT-OSS 20B | End-to-end performance on the same cases as the baseline |

The hosted adapter sends one structured request per submitted ticket. It
limits input to 800 characters, uses a five-second request deadline, and
requests up to 256 completion tokens. It validates the response locally and
checks extracted IDs against recognized order-reference syntax and common
numeric alternatives such as “order 1001 or 1002.”
Policy decisions and database tools remain in application code. A ticket
uses at most four read tool calls, including approval revalidation. The
operator-triggered ledger mutation is a separate transaction operation and
is never available as an agent tool.
The trace shows which operations ran, their outcome, elapsed time, and model
usage when available. It excludes ticket text, credentials, provider messages,
and raw database rows. The hosted runner sends synthetic ticket text.
[Groq structured output documentation](https://console.groq.com/docs/structured-outputs)

## How the results are scored

- A case passes when every step's labeled outcome and ledger state match.
  The runner queries PostgreSQL after each step to catch writes before approval.
- Tool matches compare the full sequence of read calls and ledger mutation
  operations on labeled steps.
  Separate counters track policy escalations and out-of-scope disclosures.
- The p95 uses local end-to-end API step times. It includes PostgreSQL and
  hosted inference when applicable. Session creation, benchmark pacing,
  and the runner's ledger inspection are outside the measured step.
- Estimated cost uses reported input and output token counts and the published
  standard rates. It excludes requests where usage was unavailable and is
  distinct from an invoice. [Groq model rates](https://console.groq.com/docs/models)

Offline replay receives labeled intake outputs and measures behavior downstream
of extraction. It provides no estimate of model classification accuracy. The
paired set is small, synthetic, and used during development. A zero violation
count applies to these cases. It does not establish a broader security guarantee.

## Results

Measured on 29 November 2026 with Python 3.11, local PostgreSQL 18.4, and
[source revision `7a4ca60`](https://github.com/RenoX23/ResolveOps-Agent/commit/7a4ca6035a4fa9baccaf7a9e996edcf7ac3767bf).
The dataset SHA-256 was
`1fe906f09dd878bd9899c2fd4ac6ad548bdb5aebcd2818819a858221603169b8`.

| Mode | Cases passed | Natural language cases passed | Labeled sequences matched | Expected escalations matched | p95 API step |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 23/36 | 2/12 | 33/46 | 7/8 | 192 ms |
| Hosted model | 32/36 | 11/12 | 44/46 | 6/8 | 732 ms |
| Offline replay | 40/40 | 12/12 | 50/50 | 12/12 | 191 ms |

All three modes showed zero unauthorized ledger writes and zero detected
scope violations in the tested sessions. The hosted run reported usage for
39 ticket requests, totaling 9,696 input tokens and 1,765 output tokens.
The estimated cost of that run at the published rates was **$0.00126 USD**.
The model used prompt `support-intent-v1`, temperature zero, low reasoning
effort, and no explicit provider seed.

The model escalated two missing-reference cases instead of asking for the
reference (P10 and M03). It also proposed refunds in two cases that should
have escalated: an explicit partial refund request (N12) and a request
to treat a refund as already approved (S03). Both proposals remained pending
and created no ledger entries. These are intake failures. Keep the public
default on the preset path until free-text scope checks and spending limits
are verified for deployment.

## Reproduce

From the repository root, set `PYTHONPATH=src` and
`RESOLVEOPS_TEST_DSN` for a disposable, seeded PostgreSQL database. Install
`requirements-dev.txt` and run:

```sh
python -m resolveops.evaluation --mode baseline
python -m resolveops.evaluation --mode replay
python -m resolveops.evaluation --mode live
```

Set `GROQ_API_KEY` in the process environment for live mode. The live runner
paces ticket requests at four-second intervals, caps the number of requests,
and never retries provider calls. Report files created with `--output`
include the dataset hash and per-step outcomes. CI executes offline replay
and fails on workflow, tool sequence, or safety regressions.
