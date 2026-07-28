# stripe-automation

An automated triage system for payment failures, with a human in the loop before anything goes out.

## What problem this solves

Stripe sends a webhook every time something goes wrong with a payment — a card expired, a bank declined it, a customer cancelled, or a charge got flagged as fraud. All of them arrive as the same kind of raw JSON blob. Normally someone has to read each one, work out what actually happened, and write back to the customer. That's slow and repetitive.

But you can't fully automate it either, because you don't want an LLM emailing paying customers unsupervised. A wrong classification or an off-tone draft is expensive to undo.

So this system automates the judgment and the writing, and stops short of the sending. The agent produces a *proposal*; a person signs off before it becomes an *action*.

## How it works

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

**1. Stripe calls `/webhook`.** A payment fails somewhere, Stripe POSTs the event.

**2. Verify it's really from Stripe.** Anyone on the internet can POST to a public URL. Stripe signs every request with a shared secret, and `stripe.Webhook.construct_event` checks that signature. Bad signature means a 400 and nothing else happens. This is the security boundary of the whole system.

**3. Check whether this event was already handled.** Stripe retries webhooks after timeouts and network hiccups, so the same event can arrive more than once. Without a dedupe check you'd email a customer three times about one failed card. The event ID is looked up in the Supabase `approval_queue` table — because that's a real database rather than process memory, the check survives restarts and works across multiple server instances.

**4. Filter to relevant event types.** Stripe fires webhooks for dozens of event types. Only five are handled here: failed charges, failed payment intents, failed invoices, cancelled subscriptions, and disputes. Everything else is ignored immediately.

**5. Run the LangGraph agent.** Three steps:

- **classify** — Gemini reads the event and buckets it into `expired_card`, `declined`, `cancellation`, or `possible_fraud`.
- **draft** — Gemini writes a response, and what it writes depends on the classification. Fraud gets an internal note for the account team; everything else gets a customer-facing email asking them to update their payment method. That branch matters — you never want a cheerful "please update your card!" email going out on a suspected-fraud event.
- **hubspot** — runs only for `possible_fraud`. Opens a HIGH-priority ticket so a human actually gets paged. If HubSpot is down, the error is caught and recorded rather than failing the whole webhook.

LangGraph is what wires these into a graph with a conditional edge, instead of hand-rolled if-statements.

**6. Write to the approval queue.** Classification, draft, and HubSpot ticket ID (if any) go into Supabase with `status = "pending"`. Nothing has reached the customer at this point.

**7. A human approves or rejects.** `GET /approvals` shows what's waiting; `POST /approve/{event_id}` or `POST /reject/{event_id}` resolves it. Only approval triggers the send — and that send is currently mocked, meaning it logs the draft rather than actually emailing anyone.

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

## Layout

- `app/main.py` — FastAPI app, webhook and approval endpoints.
- `app/agent.py` — LangGraph graph (`classify` → `draft` → conditional `hubspot`) using Gemini 2.5 Flash.
- `app/db.py` — Supabase wrapper around the `approval_queue` table; doubles as the idempotency store.
- `app/eval.py` — accuracy check for the classify node against a hand-labeled event set. This is how you catch the classifier silently regressing after a prompt change.
- `eval/labeled_events.json` — the labeled events the eval runs against.
- `payment_triage_agent_starter.md` — original design spec for the full build.

## Status

Working end to end, with these gaps:

- `/approve` doesn't actually send anything — it logs the draft.
- The eval covers classification only, not draft quality or the HubSpot branch.
- No tests for malformed or out-of-order payloads.
