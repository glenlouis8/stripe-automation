# stripe-automation

Payment triage agent for Stripe webhooks. Listens for failed charges, disputes, and cancellations, classifies them with an LLM, drafts a response, opens a HubSpot ticket for high-severity cases, and queues everything for human approval before anything gets sent.

## Flow

```
Stripe webhook → signature verify → dedupe → classify (LLM) → draft (LLM)
                                                    │
                                          possible_fraud? ──yes──> HubSpot ticket
                                                    │
                                                    v
                                     Supabase approval_queue (status: pending)
                                                    │
                                    human calls /approve or /reject
                                                    │
                                       /approve → mocked send (logged only)
```

## Setup

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
```

Create a `.env` file with:

```
STRIPE_WEBHOOK_SECRET=
GOOGLE_API_KEY=
HUBSPOT_API_KEY=
SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=
```

Supabase needs an `approval_queue` table with columns for `event_id`, `classification`, `draft`, `hubspot_ticket_id`, and `status` (defaulting to `"pending"`).

## Running

Start the server:

```bash
uv run uvicorn app.main:app --reload
```

Forward real Stripe test events to it:

```bash
stripe listen --forward-to localhost:8000/webhook
```

Fire a fake event through the forwarder:

```bash
stripe trigger payment_intent.payment_failed
```

Run the LangGraph agent standalone against a hardcoded sample fraud event:

```bash
uv run python -m app.agent
```

Run the classification eval against the labeled dataset in `eval/labeled_events.json`:

```bash
uv run python -m app.eval
```

## API

- `POST /webhook` — Stripe webhook receiver. Verifies signature, dedupes, classifies, drafts, and queues.
- `GET /approvals` — list pending approval-queue entries.
- `POST /approve/{event_id}` — mark an entry approved (logs a mocked send).
- `POST /reject/{event_id}` — mark an entry rejected.

## Architecture

- `app/main.py` — FastAPI app and webhook/approval endpoints.
- `app/agent.py` — LangGraph graph (`classify` → `draft` → conditional `hubspot`) using Gemini 2.5 Flash.
- `app/db.py` — Supabase client wrapper around the `approval_queue` table; doubles as the idempotency store.
- `app/eval.py` — accuracy check for the classify node against a labeled event set.
- `payment_triage_agent_starter.md` — original design spec for the full build.

## Status

Real send on `/approve` is not wired up — it's a mocked/logged action for now. Eval only covers classification, not drafting or HubSpot ticket creation.
