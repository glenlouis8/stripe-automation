import os

from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_ROLE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)


def event_seen(event_id: str) -> bool:
    result = supabase.table("approval_queue").select("event_id").eq("event_id", event_id).execute()
    return len(result.data) > 0


def insert_pending(event_id: str, classification: str, draft: str, hubspot_ticket_id: str | None) -> None:
    supabase.table("approval_queue").insert({
        "event_id": event_id,
        "classification": classification,
        "draft": draft,
        "hubspot_ticket_id": hubspot_ticket_id,
    }).execute()


def list_pending():
    result = supabase.table("approval_queue").select("*").eq("status", "pending").execute()
    return result.data


def set_status(event_id: str, status: str):
    result = supabase.table("approval_queue").update({"status": status}).eq("event_id", event_id).execute()
    return result.data[0] if result.data else None
