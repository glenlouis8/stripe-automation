import os
from typing import TypedDict, NotRequired

import httpx
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph

load_dotenv()

llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash")

HUBSPOT_API_KEY = os.environ["HUBSPOT_API_KEY"]


class AgentState(TypedDict):
    event: dict
    classification: NotRequired[str]
    draft: NotRequired[str]
    hubspot_ticket_id: NotRequired[str]
    hubspot_error: NotRequired[str]


HIGH_SEVERITY_CLASSIFICATIONS = {"possible_fraud"}


async def classify_node(state: AgentState) -> dict:
    event = state["event"]
    prompt = f"""Classify this Stripe payment event into exactly one category:
expired_card, declined, cancellation, possible_fraud

Event: {event}

Respond with only the category name, nothing else."""
    response = await llm.ainvoke(prompt)
    return {"classification": response.content.strip()}


async def draft_node(state: AgentState) -> dict:
    event = state["event"]
    classification = state["classification"]

    if classification in HIGH_SEVERITY_CLASSIFICATIONS:
        prompt = f"""Write a short internal note (2-3 sentences) for the account team about this
possible fraud event on a customer's payment. This is NOT customer-facing, it's
an internal flag. Mention the risk signal and recommend next steps.

Event: {event}

Respond with only the note text, nothing else."""
    else:
        prompt = f"""Write a short, friendly customer-facing email (2-3 sentences) about this
payment issue, classified as "{classification}". Ask them to update their payment
method or reach out if they have questions. Do not mention internal details like
risk scores.

Event: {event}

Respond with only the email text, nothing else."""

    response = await llm.ainvoke(prompt)
    return {"draft": response.content.strip()}


async def hubspot_node(state: AgentState) -> dict:
    event = state["event"]
    draft = state["draft"]
    charge_id = event["data"]["object"]["id"]

    payload = {
        "properties": {
            "subject": f"Possible fraud flag — {charge_id}",
            "content": draft,
            "hs_pipeline": "0",
            "hs_pipeline_stage": "1",
            "hs_ticket_priority": "HIGH",
        }
    }
    headers = {"Authorization": f"Bearer {HUBSPOT_API_KEY}"}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.hubapi.com/crm/v3/objects/tickets",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
        ticket_id = response.json()["id"]
        print("Created HubSpot ticket:", ticket_id)
        return {"hubspot_ticket_id": ticket_id}
    except httpx.HTTPError as e:
        print("HubSpot ticket creation failed:", e)
        return {"hubspot_error": str(e)}


def route_after_draft(state: AgentState) -> str:
    if state["classification"] in HIGH_SEVERITY_CLASSIFICATIONS:
        return "hubspot"
    return END


graph = StateGraph(AgentState)
graph.add_node("classify", classify_node)
graph.add_node("draft", draft_node)
graph.add_node("hubspot", hubspot_node)
graph.add_edge(START, "classify")
graph.add_edge("classify", "draft")
graph.add_conditional_edges("draft", route_after_draft, {"hubspot": "hubspot", END: END})
graph.add_edge("hubspot", END)
compiled_graph = graph.compile()


if __name__ == "__main__":
    real_event = {
        "id": "evt_fake_fraud_test_001",
        "object": "event",
        "type": "charge.failed",
        "data": {
            "object": {
                "id": "ch_fake_fraud_test_001",
                "object": "charge",
                "amount": 250000,
                "currency": "usd",
                "status": "failed",
                "failure_code": "fraudulent",
                "failure_message": "The charge was flagged as fraudulent.",
                "outcome": {
                    "reason": "highest_risk_level",
                    "risk_level": "highest",
                    "risk_score": 97,
                    "type": "blocked",
                },
            }
        },
    }
    import asyncio

    result = asyncio.run(compiled_graph.ainvoke({"event": real_event}))
    print(result)
