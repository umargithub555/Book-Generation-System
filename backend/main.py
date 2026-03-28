"""
Automated Book Generation System — FastAPI Backend
Main application entry point with all API endpoints.

"""

import os
import traceback
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from typing import Optional, List
from dotenv import load_dotenv

load_dotenv()

# Import services
from backend.services import supabase_service as db
from backend.services import llm_service as llm
from backend.services import email_service as email
from backend.services import docx_service as docs
from backend.services import excel_service as excel



app = FastAPI(
    title="Book Generation System API",
    description="Automated book generation with LLM, Supabase, and human-in-the-loop review",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

INPUT_FILE = os.getenv("INPUT_FILE", "./input/books_input.xlsx")


#  pydantic schema models

class ProcessInputRequest(BaseModel):
    file_path: Optional[str] = None  # Override default input file
    row_index: Optional[int] = 0    # Which row to process


class GenerateOutlineRequest(BaseModel):
    book_id: str
    regenerate: Optional[bool] = False  # True = use notes_on_outline_after


class GenerateChapterRequest(BaseModel):
    book_id: str
    chapter_id: str
    use_notes: Optional[bool] = False  # True = use chapter_notes in prompt


class GenerateAllChaptersRequest(BaseModel):
    book_id: str


class CompileBookRequest(BaseModel):
    book_id: str
    format: Optional[str] = "both"  # "docx", "txt", or "both"


# Interactive Endpoints

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "Book Generation System API"}


@app.get("/books")
def list_books():
    """List all books in the database."""
    books = db.get_all_books()
    return {"books": books, "count": len(books)}


@app.get("/status/{book_id}")
def get_book_status(book_id: str):
    """Get the full status of a book including all chapters."""
    book = db.get_book(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = db.get_chapters(book_id)
    total_chapters = len(chapters)
    completed = sum(1 for c in chapters if c.get("status") == "approved")
    
    return {
        "book": book,
        "chapters": chapters,
        "progress": {
            "total_chapters": total_chapters,
            "completed_chapters": completed,
            "percentage": int((completed / total_chapters * 100) if total_chapters else 0),
        }
    }


@app.post("/process-input")
def process_input(request: ProcessInputRequest):
    """
    STAGE 1 — Load book data from Excel into Supabase.
    Reads a row from the Excel input file and creates a book record.
    """
    try:
        filepath = request.file_path or INPUT_FILE
        book_data = excel.read_single_book(filepath, request.row_index)
        
        if not book_data:
            raise HTTPException(status_code=400, detail="No data found in input file")
        
        title = book_data.get("title")
        if not title:
            raise HTTPException(status_code=400, detail="Title is required in input file")
        
        notes_before = book_data.get("notes_on_outline_before")
        
        # Create book record
        book = db.create_book(title=title, notes_on_outline_before=notes_before)
        book_id = book["id"]
        
        # Log event
        db.log_event(book_id, "input", f"Book record created from Excel row {request.row_index}")
        
        # Check if we can proceed (notes required before generating outline)
        if not notes_before:
            db.log_event(book_id, "input", "Paused — notes_on_outline_before is missing")
            email.notify_paused(title, "notes_on_outline_before is required before generating the outline")
            return {
                "status": "paused",
                "message": "Book created but paused — please add notes_on_outline_before",
                "book_id": book_id,
                "book": book,
            }
        
        db.log_event(book_id, "input", "Book ready for outline generation")
        return {
            "status": "ready",
            "message": "Book loaded. Call /generate-outline to proceed.",
            "book_id": book_id,
            "book": book,
        }

    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing input: {str(e)}")


@app.post("/generate-outline")
def generate_outline(request: GenerateOutlineRequest):
    """
    STAGE 1 — Generate or regenerate the book outline.
    
    Logic:
    - Only generates if notes_on_outline_before exists
    - If regenerate=True, uses notes_on_outline_after as well
    - After generation, checks status_outline_notes:
        yes → wait for editor notes
        no_notes_needed → proceeds (returns trigger signal)
        no/empty → pauses
    """
    book = db.get_book(request.book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    title = book["title"]
    notes_before = book.get("notes_on_outline_before")
    notes_after = book.get("notes_on_outline_after") if request.regenerate else None

    # Gate: notes_on_outline_before must exist
    if not notes_before:
        db.log_event(request.book_id, "outline", "Blocked — notes_on_outline_before missing")
        raise HTTPException(
            status_code=400,
            detail="Cannot generate outline — notes_on_outline_before is required"
        )

    try:
        # Generate outline via LLM
        db.log_event(request.book_id, "outline", "Generating outline via AI...")
        outline = llm.generate_outline(title, notes_before, notes_after)

        # Update book with outline
        db.update_book(request.book_id, {
            "outline": outline,
            "book_output_status": "outline_generated",
        })

        # Re-extract chapters if missing from DB
        chapters = []
        if not chapters and book.get("outline"):
            chapters = llm.extract_chapter_titles_from_outline(outline)
        
        # Create chapter records in DB
        for ch in chapters:
            db.create_chapter(
                book_id=request.book_id,
                chapter_number=ch["chapter_number"],
                title=ch["title"],
            )

        # Send email notification
        email.notify_outline_ready(title, request.book_id)
        db.log_event(request.book_id, "outline", f"Outline generated with {len(chapters)} chapters")

        # Check gate: status_outline_notes
        status = book.get("status_outline_notes", "no")

        if status == "no_notes_needed":
            return {
                "status": "proceed",
                "message": "Outline generated. Proceeding to chapter generation.",
                "outline": outline,
                "chapters_created": chapters,
                "next_action": "call /generate-all-chapters",
            }
        elif status == "yes":
            return {
                "status": "waiting",
                "message": "Outline generated. Waiting for editor notes (status_outline_notes=yes).",
                "outline": outline,
                "chapters_created": chapters,
                "next_action": "Update notes_on_outline_after then call /generate-outline with regenerate=true",
            }
        else:
            return {
                "status": "paused",
                "message": "Outline generated. Paused — update status_outline_notes to proceed.",
                "outline": outline,
                "chapters_created": chapters,
                "next_action": "Update status_outline_notes in Supabase",
            }

    except Exception as e:
        db.log_event(request.book_id, "outline", f"Error: {str(e)}")
        email.notify_error(title, str(e))
        raise HTTPException(status_code=500, detail=f"Outline generation failed: {str(e)}")


@app.post("/generate-chapter")
def generate_chapter(request: GenerateChapterRequest):
    """
    STAGE 2 — Generate a single chapter with context from previous chapters.
    
    Logic:
    - Gets summaries of all previous chapters for context
    - Generates chapter content via LLM
    - Generates and stores chapter summary
    - Checks chapter_notes_status gate
    """
    book = db.get_book(request.book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    chapters = db.get_chapters(request.book_id)
    chapter = next((c for c in chapters if c["id"] == request.chapter_id), None)
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter_number = chapter["chapter_number"]
    chapter_title = chapter["title"]
    outline = book.get("outline", "")

    # Get previous chapter summaries for context chaining
    previous_summaries = db.get_chapter_summaries(request.book_id, chapter_number)

    # Get chapter-specific notes if applicable
    chapter_notes = None
    if request.use_notes and chapter.get("chapter_notes_status") == "yes":
        chapter_notes = chapter.get("chapter_notes")

    try:
        db.log_event(
            request.book_id, "chapter",
            f"Generating Chapter {chapter_number}: {chapter_title}"
        )

        # Generate chapter content
        content = llm.generate_chapter(
            book_title=book["title"],
            chapter_number=chapter_number,
            chapter_title=chapter_title,
            outline=outline,
            previous_summaries=previous_summaries,
            chapter_notes=chapter_notes,
        )

        # Generate summary for future context chaining
        summary = llm.generate_chapter_summary(chapter_title, content)

        # Update chapter in DB
        db.update_chapter(request.chapter_id, {
            "content": content,
            "summary": summary,
            "status": "draft",
        })

        # Send notification
        email.notify_chapter_ready(
            book["title"], chapter_number, chapter_title, request.book_id, request.chapter_id
        )

        # Check gate: chapter_notes_status
        notes_status = chapter.get("chapter_notes_status", "no")

        if notes_status == "no_notes_needed":
            db.update_chapter(request.chapter_id, {"status": "approved"})
            return {
                "status": "approved",
                "message": f"Chapter {chapter_number} generated and auto-approved.",
                "chapter_id": request.chapter_id,
                "content_preview": content[:300] + "...",
            }
        elif notes_status == "yes":
            return {
                "status": "waiting",
                "message": f"Chapter {chapter_number} generated. Waiting for editor notes.",
                "chapter_id": request.chapter_id,
                "content_preview": content[:300] + "...",
            }
        else:
            return {
                "status": "paused",
                "message": f"Chapter {chapter_number} generated. Update chapter_notes_status to proceed.",
                "chapter_id": request.chapter_id,
                "content_preview": content[:300] + "...",
            }

    except Exception as e:
        db.log_event(request.book_id, "chapter", f"Error in Chapter {chapter_number}: {str(e)}")
        email.notify_error(book["title"], f"Chapter {chapter_number} error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Chapter generation failed: {str(e)}")


@app.post("/generate-all-chapters")
def generate_all_chapters(request: GenerateAllChaptersRequest):
    """
    STAGE 2 (Auto) — Generate all chapters sequentially.
    Each chapter uses summaries of all previous chapters as context.
    Only processes chapters where chapter_notes_status = 'no_notes_needed'.
    """
    book = db.get_book(request.book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    if not book.get("outline"):
        raise HTTPException(status_code=400, detail="No outline found. Generate outline first.")

    chapters = db.get_chapters(request.book_id)
    
    # Re-fetch if missing from DB
    if not chapters and book.get("outline"):
        extracted_chapters = llm.extract_chapter_titles_from_outline(book["outline"])
        for ch in extracted_chapters:
            db.create_chapter(
                book_id=request.book_id,
                chapter_number=ch["chapter_number"],
                title=ch["title"],
            )
        chapters = db.get_chapters(request.book_id)

    results = []

    for chapter in chapters:
        if chapter.get("status") == "approved":
            results.append({
                "chapter_number": chapter["chapter_number"],
                "status": "already_approved",
                "skipped": True,
            })
            continue

        if chapter.get("chapter_notes_status") not in ("no_notes_needed", "no", None, ""):
            results.append({
                "chapter_number": chapter["chapter_number"],
                "status": "waiting_for_notes",
                "skipped": True,
            })
            continue

        chapter_number = chapter["chapter_number"]
        previous_summaries = db.get_chapter_summaries(request.book_id, chapter_number)

        try:
            content = llm.generate_chapter(
                book_title=book["title"],
                chapter_number=chapter_number,
                chapter_title=chapter["title"],
                outline=book["outline"],
                previous_summaries=previous_summaries,
            )
            summary = llm.generate_chapter_summary(chapter["title"], content)

            db.update_chapter(chapter["id"], {
                "content": content,
                "summary": summary,
                "status": "draft",
                "chapter_notes_status": "no",
            })

            db.log_event(request.book_id, "chapter", f"Chapter {chapter_number} auto-generated")
            email.notify_chapter_ready(book["title"], chapter_number, chapter["title"], request.book_id, chapter["id"])

            results.append({
                "chapter_number": chapter_number,
                "title": chapter["title"],
                "status": "generated",
                "content_length": len(content),
            })

        except Exception as e:
            results.append({
                "chapter_number": chapter_number,
                "status": "error",
                "error": str(e),
            })

    # Update book status
    db.update_book(request.book_id, {"book_output_status": "chapters_complete"})

    return {
        "status": "complete",
        "message": f"All chapters processed for: {book['title']}",
        "results": results,
        "next_action": "call /compile-book",
    }


@app.post("/compile-book")
def compile_book(request: CompileBookRequest):
    """
    STAGE 3 — Compile all approved chapters into final .docx and/or .txt.
    
    Logic:
    - Checks final_review_notes_status
    - Only compiles if no_notes_needed or notes exist
    - Generates .docx file
    - Updates book_output_status
    - Sends final email notification
    """
    book = db.get_book(request.book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    final_status = book.get("final_review_notes_status", "no")
    
    if final_status == "no" or final_status is None:
        raise HTTPException(
            status_code=400,
            detail="Cannot compile — set final_review_notes_status to 'no_notes_needed' or 'yes'"
        )

    chapters = db.get_chapters(request.book_id)
    approved_chapters = [c for c in chapters if c.get("status") == "approved"]

    if not approved_chapters:
        raise HTTPException(status_code=400, detail="No chapters with content found")

    try:
        files_generated = []

        # Generate .docx
        if request.format in ("docx", "both"):
            docx_path = docs.generate_docx(
                book_title=book["title"],
                outline=book.get("outline", ""),
                chapters=approved_chapters,
                book_id=request.book_id,
            )
            files_generated.append(docx_path)

        # Generate .txt
        if request.format in ("txt", "both"):
            txt_path = docs.generate_txt(
                book_title=book["title"],
                outline=book.get("outline", ""),
                chapters=approved_chapters,
                book_id=request.book_id,
            )
            files_generated.append(txt_path)

        # Update book status
        db.update_book(request.book_id, {"book_output_status": "ready"})
        db.log_event(request.book_id, "final", f"Book compiled: {', '.join(files_generated)}")

        # Send final email
        email.notify_book_complete(
            book["title"],
            request.book_id,
            f"Files saved: {', '.join(files_generated)}"
        )

        return {
            "status": "success",
            "message": f"Book compiled successfully!",
            "title": book["title"],
            "files": files_generated,
            "chapters_included": len(approved_chapters),
        }

    except Exception as e:
        db.log_event(request.book_id, "final", f"Compilation error: {str(e)}")
        email.notify_error(book["title"], f"Compilation failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Compilation failed: {str(e)}")


@app.get("/download/{book_id}")
def download_book(book_id: str, format: str = "docx"):
    """Download the compiled book file."""
    import glob
    output_dir = os.getenv("OUTPUT_DIR", "./output")
    pattern = os.path.join(output_dir, f"*{book_id[:8]}*.{format}")
    files = glob.glob(pattern)
    
    if not files:
        raise HTTPException(status_code=404, detail=f"No {format} file found for this book")
    
    return FileResponse(
        files[0],
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=os.path.basename(files[0])
    )


# Review Portal

@app.get("/review-outline/{book_id}", response_class=HTMLResponse)
def review_outline_ui(book_id: str):
    """Show the generated outline for review before approving."""
    try:
        book = db.get_book(book_id)
        if not book:
            return "<h1>Book Not Found</h1>"
            
        outline_html = book['outline'].replace("\n", "<br>")
        
        return f"""
        <html>
            <head>
                <style>
                    body {{ font-family: 'Inter', sans-serif; background: #f8f9fa; color: #333; line-height: 1.6; padding: 40px; }}
                    .container {{ max-width: 800px; margin: 0 auto; background: white; padding: 40px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
                    h1 {{ color: #1a1a2e; border-bottom: 2px solid #e94560; padding-bottom: 10px; }}
                    .content {{ background: #fdfdfd; padding: 20px; border-radius: 8px; border: 1px solid #eee; margin: 20px 0; font-size: 16px; white-space: pre-wrap; }}
                    .btn {{ background: #e94560; color: white; padding: 15px 30px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block; cursor: pointer; border: none; font-size: 16px; }}
                    .btn:hover {{ background: #d63d55; }}
                    .footer {{ margin-top: 30px; font-size: 12px; color: #999; text-align: center; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <h1>📋 Review Outline: {book['title']}</h1>
                    <p>Please review the AI-generated outline below. If you are satisfied, click the button to start chapter generation.</p>
                    
                    <div class="content">{book['outline']}</div>
                    
                    <div style="text-align: center; margin-top: 40px;">
                        <a href="/approve-outline/{book_id}" class="btn">✅ LOOKS GOOD, START WRITING</a>
                    </div>
                </div>
                <div class="footer">Automated Book Generation System — Gemini 2.0 Flash</div>
            </body>
        </html>
        """
    except Exception as e:
        return f"<h1>Error: {str(e)}</h1>"


@app.get("/review-chapter/{chapter_id}", response_class=HTMLResponse)
def review_chapter_ui(chapter_id: str):
    """Show the generated chapter for review before approving."""
    try:
        client = db.get_client()
        result = client.table("chapters").select("*, books(id, title)").eq("id", chapter_id).execute()
        if not result.data:
            return "<h1>Chapter Not Found</h1>"
            
        chapter = result.data[0]
        book = chapter['books']
        
        return f"""
        <html>
            <head>
                <style>
                    body {{ font-family: 'Inter', sans-serif; background: #f8f9fa; color: #333; line-height: 1.6; padding: 40px; }}
                    .container {{ max-width: 900px; margin: 0 auto; background: white; padding: 50px; border-radius: 12px; box-shadow: 0 4px 15px rgba(0,0,0,0.05); }}
                    h1 {{ color: #1a1a2e; margin-bottom: 5px; }}
                    h2 {{ color: #e94560; margin-top: 0; font-weight: 400; }}
                    .content {{ background: #fff; padding: 30px; border-radius: 8px; border-left: 5px solid #16213e; margin: 30px 0; font-size: 18px; line-height: 1.8; color: #2c3e50; }}
                    .btn {{ background: #16213e; color: white; padding: 15px 40px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block; cursor: pointer; border: none; font-size: 16px; }}
                    .btn:hover {{ background: #0f1c2d; }}
                    .summary {{ background: #e8f4f8; padding: 15px; border-radius: 6px; font-style: italic; margin-bottom: 20px; font-size: 14px; color: #555; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <h1>📖 Chapter {chapter['chapter_number']}</h1>
                    <h2>{chapter['title']}</h2>
                    <p style="color: #999;">Book: {book['title']}</p>
                    
                    <div class="summary"><b>AI Summary:</b> {chapter['summary']}</div>
                    <div class="content">{chapter['content']}</div>
                    
                    <div style="text-align: center; margin-top: 40px;">
                        <a href="/approve-chapter/{chapter_id}" class="btn">✅ APPROVE & PROCEED TO NEXT</a>
                    </div>
                </div>
            </body>
        </html>
        """
    except Exception as e:
        return f"<h1>Error: {str(e)}</h1>"

@app.get("/approve-outline/{book_id}", response_class=HTMLResponse)
def approve_outline_final(book_id: str):
    """Finalize outline approval."""
    try:
        book = db.get_book(book_id)
        db.update_book(book_id, {
            "status_outline_notes": "no_notes_needed",
            "book_output_status": "outline_approved"
        })
        db.log_event(book_id, "outline", "Approved via Review Portal")
        return f"<html><body style='font-family: Arial; text-align: center; padding: 50px;'><h1 style='color: #2c3e50;'>✅ Outline Approved!</h1><p>Stage 2 is now unlocked for <b>{book['title']}</b>.</p></body></html>"
    except Exception as e: return f"<h1>Error: {str(e)}</h1>"

@app.get("/approve-chapter/{chapter_id}", response_class=HTMLResponse)
def approve_chapter_final(chapter_id: str):
    """Finalize chapter approval and check if book is ready for compile."""
    try:
        # 1. Update Chapter Status
        db.update_chapter(chapter_id, {
            "chapter_notes_status": "no_notes_needed", "status": "approved"
        })
        
        # 2. Check if all chapters for this book are now approved
        client = db.get_client()
        curr = client.table("chapters").select("book_id").eq("id", chapter_id).execute()
        book_id = curr.data[0]['book_id']
        book = db.get_book(book_id)
        
        all_ch = db.get_chapters(book_id)
        all_approved = all(c['status'] == 'approved' for c in all_ch)
        
        msg = "The system will move to the next chapter."
        if all_approved:
            msg = "<b>ALL CHAPTERS APPROVED!</b> Check your email for the final assembly link."
            email.notify_ready_for_compile(book['title'], book_id)
            
        return f"<html><body style='font-family: Arial; text-align: center; padding: 50px;'><h1 style='color: #2c3e50;'>✅ Chapter Approved!</h1><p>{msg}</p></body></html>"
    except Exception as e: return f"<h1>Error: {str(e)}</h1>"


@app.get("/approve-final/{book_id}", response_class=HTMLResponse)
def approve_final_ui(book_id: str, mode: str = "download"):
    """Handle final approval with choice of compilation mode."""
    try:
        book = db.get_book(book_id)
        db.update_book(book_id, {"final_review_notes_status": "no_notes_needed"})
        
        if mode == "n8n":
            db.update_book(book_id, {"book_output_status": "authorized_for_n8n"})
            db.log_event(book_id, "final", "Authorized for manual n8n compilation")
            return f"""
            <html>
                <body style="font-family: Arial; text-align: center; padding: 50px;">
                    <h1 style="color: #2c3e50;">✅ Status Updated</h1>
                    <p>The status for <b>{book['title']}</b> is now set to <i>'no_notes_needed'</i>.</p>
                    <p>You can now go to <b>n8n</b> and execute <b>Stage 3 (Final Compiler)</b> manually.</p>
                </body>
            </html>
            """
        
        # Default: Download mode
        chapters = db.get_chapters(book_id)
        approved_chapters = [c for c in chapters if c.get("status") == "approved"]
        
        docx_path = docs.generate_docx(
            book_title=book["title"],
            outline=book.get("outline", ""),
            chapters=approved_chapters,
            book_id=book_id,
        )
        
        db.update_book(book_id, {"book_output_status": "ready"})
        db.log_event(book_id, "final", "Book compiled via direct download")
        
        download_url = f"/download/{book_id}?format=docx"

        return f"""
        <html>
            <body style="font-family: Arial; text-align: center; padding: 50px;">
                <h1 style="color: #2c3e50;">🎊 Assembly Complete!</h1>
                <p><b>{book['title']}</b> is ready for download.</p>
                <div style="margin-top: 30px;">
                    <a href="{download_url}" style="background-color: #2c3e50; color: white; padding: 15px 30px; text-decoration: none; border-radius: 5px; font-weight: bold;">
                        📥 DOWNLOAD .DOCX
                    </a>
                </div>
                <hr style="margin: 40px 0; border: none; border-top: 1px solid #eee;">
                <p style="color: #999;">Or, if you prefer using the workflow:</p>
                <p><a href="/approve-final/{book_id}?mode=n8n" style="color: #666;">Switch to n8n Mode</a></p>
            </body>
        </html>
        """
    except Exception as e: return f"<h1>Error: {str(e)}</h1>"
