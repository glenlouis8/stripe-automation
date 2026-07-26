# Payment Triage Agent — Starter Brief

## Pitch
An AI agent that reads incoming Stripe payment-failure events (via webhook), classifies each one (expired card, declined, cancellation attempt, possible fraud), drafts the right response, and puts it in an approval queue for a human to review before anything sends. On high-severity classifications (real disputes, fraud flags), it also opens a ticket in a CRM (HubSpot free tier) so the account team has visibility, proving multi-system orchestration, not just a single webhook handler. Same pattern as Remedi (scan -> decide -> human-approval gate -> act), applied to payments ops instead of AWS security.

## The story (for resume/interview framing)
A finance/ops person at a subscription company manually triages every failed payment: is this a card issue, a cancellation, fraud? They read it, decide, write a response, and if it's serious, manually go create a CRM ticket so the account manager knows too, dozens of times a day, across two different tools. This agent reads and drafts automatically, and for the serious cases it also opens the CRM ticket itself. The human just reviews the approval queue and clicks approve. Turns "write 50 responses and manually flag the serious ones in another tool" into "review 50 drafts, everything else is already wired up."

## Architecture
1. Stripe (test mode, no real money) fires a webhook on a payment event (`charge.failed`, `customer.subscription.deleted`, etc.)
2. FastAPI endpoint receives it, verifies the Stripe webhook signature (this is the real "integration wall" skill: auth, signature verification, idempotency, retries)
3. LangGraph agent node classifies the event type and severity
4. Agent drafts a response (email text, Slack message, internal note) based on classification
5. If severity is high (real dispute, fraud flag), agent also creates a ticket/note in HubSpot's free CRM API, second system, second auth flow, second failure mode to handle
6. Draft (and CRM ticket, if any) goes into an approval queue (a simple DB table + API endpoint), not sent/created automatically
7. A human calls an `/approve` or `/reject` endpoint; only on approve does the action actually fire (can mock the "send" for the demo, e.g. print/log instead of real email; HubSpot ticket creation can hit the real free-tier sandbox since it's free and reversible)

## Stack
- Python, FastAPI (webhook receiver + approval API)
- LangGraph (classification + drafting agent, matches Remedi's proven orchestration pattern)
- Stripe Python SDK, test mode only (free, no real charges, fake webhook events via Stripe CLI or dashboard)
- HubSpot API (free developer/sandbox account, CRM tickets or notes endpoint), the second system proving multi-system orchestration
- SQLite or Postgres for the approval queue (keep it simple, SQLite is fine for a demo)
- Optional later: small Next.js dashboard to view/approve visually (not needed for MVP)

## MVP scope
Backend only, no frontend. Demoable via:
- Stripe CLI forwarding test events to your local webhook endpoint
- curl/Postman hitting the `/approve` endpoint
- A script that simulates a batch of fake failed-payment events and shows the classification + draft output, including at least a few high-severity ones that trigger the HubSpot ticket path
- HubSpot free developer account/sandbox for the second-system integration (no cost, real API, real auth)

## Concepts to know going in
- **Webhooks**: HTTP POST another service sends you automatically when something happens, no polling needed
- **Webhook signature verification**: Stripe signs each payload with a secret; verify it to prove the request is really from Stripe
- **Idempotency**: webhooks can arrive twice (retries); processing the same event twice shouldn't double-send anything
- **Stripe test mode + CLI**: `stripe listen --forward-to` forwards fake test events to your local machine, free, no real money
- **Async/background processing** (optional): respond 200 OK to the webhook fast, do the AI classification after, don't block the response

## Suggested first steps in the new session
1. `stripe listen --forward-to localhost:8000/webhook` (Stripe CLI, test mode) to get real webhook payloads flowing locally
2. Build the FastAPI webhook receiver + signature verification first (the actual hard/differentiating part, don't skip it for the AI part)
3. Add the LangGraph classify+draft node once webhook ingestion works end to end
4. Add the approval-queue table + approve/reject endpoints
5. Sign up for a free HubSpot developer/sandbox account, wire up ticket creation on the high-severity branch, this is the second system that proves multi-system orchestration, don't skip it, it's the whole point of the rebuild
6. Deliberately test malformed/duplicate/out-of-order webhook payloads and handle them (idempotency), this is what "integration wall" actually means in interviews, the value is in the messy edge cases, not the happy path
7. Write 2-3 metrics worth capturing for the resume bullet later: e.g. "N events classified, X% match against a hand-labeled test set, M high-severity cases auto-ticketed in CRM, human reviews approval queue instead of every raw event across two tools"

## Reuse from existing projects
- Human-approval-gate pattern: same shape as Remedi (sibling repo `remedi`), look at how its approval gate blocks with a timeout, similar idea applies here minus the Redis part for a simpler MVP
- Eval harness habit: build a small labeled test set of fake payment events (10-20 examples) to score classification accuracy against, same discipline as FinReason/AuditAI eval suites
