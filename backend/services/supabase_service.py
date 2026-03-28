"""
Supabase client and DB queries
"""
import os
from supabase import create_client, Client
from dotenv import load_dotenv
from typing import Optional, List, Dict, Any
import uuid

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")

def get_client() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


# ──────────────────────────────────────────────
# BOOKS
# ──────────────────────────────────────────────

def create_book(title: str, notes_on_outline_before: str = None) -> Dict:
    """Insert a new book record."""
    client = get_client()
    data = {
        "title": title,
        "notes_on_outline_before": notes_on_outline_before,
        "book_output_status": "pending",
        "status_outline_notes": "no",
    }
    result = client.table("books").insert(data).execute()
    return result.data[0] if result.data else {}


def get_book(book_id: str) -> Optional[Dict]:
    """Fetch a book by ID."""
    client = get_client()
    result = client.table("books").select("*").eq("id", book_id).execute()
    return result.data[0] if result.data else None


def get_pending_books() -> List[Dict]:
    """Get all books that don't have an outline yet but have pre-notes."""
    client = get_client()
    result = (
        client.table("books")
        .select("*")
        .is_("outline", "null")
        .not_.is_("notes_on_outline_before", "null")
        .execute()
    )
    return result.data or []


def update_book(book_id: str, updates: Dict) -> Dict:
    """Update any fields on a book."""
    client = get_client()
    result = client.table("books").update(updates).eq("id", book_id).execute()
    return result.data[0] if result.data else {}


def get_all_books() -> List[Dict]:
    """Fetch all books."""
    client = get_client()
    result = client.table("books").select("*").order("created_at", desc=True).execute()
    return result.data or []


# ──────────────────────────────────────────────
# CHAPTERS
# ──────────────────────────────────────────────

def create_chapter(book_id: str, chapter_number: int, title: str) -> Dict:
    """Create a blank chapter record."""
    client = get_client()
    data = {
        "book_id": book_id,
        "chapter_number": chapter_number,
        "title": title,
        "status": "pending",
        "chapter_notes_status": "no",
    }
    result = client.table("chapters").insert(data).execute()
    return result.data[0] if result.data else {}


def get_chapters(book_id: str) -> List[Dict]:
    """Get all chapters for a book, ordered by chapter number."""
    client = get_client()
    result = (
        client.table("chapters")
        .select("*")
        .eq("book_id", book_id)
        .order("chapter_number")
        .execute()
    )
    return result.data or []


def update_chapter(chapter_id: str, updates: Dict) -> Dict:
    """Update a chapter record."""
    client = get_client()
    result = client.table("chapters").update(updates).eq("id", chapter_id).execute()
    return result.data[0] if result.data else {}


def get_chapter_summaries(book_id: str, before_chapter_number: int) -> List[Dict]:
    """Get summaries of all chapters before the given chapter number."""
    client = get_client()
    result = (
        client.table("chapters")
        .select("chapter_number, title, summary")
        .eq("book_id", book_id)
        .lt("chapter_number", before_chapter_number)
        .order("chapter_number")
        .execute()
    )
    return result.data or []


# ──────────────────────────────────────────────
# LOGS
# ──────────────────────────────────────────────

def log_event(book_id: str, stage: str, event: str):
    """Log a workflow event."""
    client = get_client()
    client.table("workflow_logs").insert({
        "book_id": book_id,
        "stage": stage,
        "event": event,
    }).execute()
