import os

import stripe
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request

from app.agent import compiled_graph
from app.db import event_seen, insert_pending, list_pending, set_status

load_dotenv()

STRIPE_WEBHOOK_SECRET = os.environ["STRIPE_WEBHOOK_SECRET"]

app = FastAPI()

RELEVANT_EVENT_TYPES = {
    "charge.failed",
    "payment_intent.payment_failed",
    "invoice.payment_failed",
    "customer.subscription.deleted",
    "charge.dispute.created",
}


@app.get("/")
def root():
    return {"status": "alive"}


@app.post("/webhook")
async def receive_webhook(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("stripe-signature")

    try:
        event = stripe.Webhook.construct_event(
            raw_body, signature, STRIPE_WEBHOOK_SECRET
        )
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(status_code=400, detail="Invalid signature")

    if event_seen(event["id"]):
        print("Duplicate event, skipping:", event["id"])
        return {"status": "duplicate"}

    if event["type"] not in RELEVANT_EVENT_TYPES:
        print("Ignoring irrelevant event type:", event["type"])
        return {"status": "ignored"}

    result = await compiled_graph.ainvoke({"event": event})
    print("Classification:", result["classification"])
    print("Draft:", result["draft"])
    if "hubspot_ticket_id" in result:
        print("HubSpot ticket:", result["hubspot_ticket_id"])
    elif "hubspot_error" in result:
        print("HubSpot ticket creation failed:", result["hubspot_error"])

    insert_pending(
        event_id=event["id"],
        classification=result["classification"],
        draft=result["draft"],
        hubspot_ticket_id=result.get("hubspot_ticket_id"),
    )
    return {"status": "received"}


@app.get("/approvals")
def get_approvals():
    return list_pending()


@app.post("/approve/{event_id}")
def approve(event_id: str):
    row = set_status(event_id, "approved")
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    print("Approved, sending (mocked):", row["draft"])
    return row


@app.post("/reject/{event_id}")
def reject(event_id: str):
    row = set_status(event_id, "rejected")
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return row
