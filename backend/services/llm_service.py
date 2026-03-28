"""
Handles all AI generation using Google Gemini 2.0 Flash
"""
import os
from google import genai
from dotenv import load_dotenv
from typing import List, Dict, Optional

load_dotenv()

# Initialize the new Gemini Client
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
MODEL_ID = "gemini-2.0-flash"


def generate_outline(title: str, notes_before: str, notes_after: Optional[str] = None) -> str:
    """
    Generate a book outline from title + notes.
    If notes_after is provided, it means we're regenerating the outline.
    """
    if notes_after:
        prompt = f"""You are a professional book author and editor.

A book outline was previously generated for the title: "{title}"

The editor has reviewed it and provided feedback. Please REGENERATE an improved outline.

Editor's original notes (before outline): {notes_before}
Editor's feedback (after reviewing outline): {notes_after}

Generate a detailed, well-structured book outline with:
- Introduction
- exactly 3 numbered chapters with titles and 2-3 sentence descriptions
- Conclusion

Format clearly with chapter numbers and descriptions."""
    else:
        prompt = f"""You are a professional book author and editor.

Please create a detailed book outline for the following:

Title: "{title}"
Author's Notes: {notes_before}

Generate a comprehensive book outline with:
- Introduction
- 6-10 numbered chapters with titles and 2-3 sentence descriptions
- Conclusion

Format clearly with chapter numbers and detailed descriptions for each chapter."""

    response = client.models.generate_content(model=MODEL_ID, contents=prompt)
    return response.text


def generate_chapter(
    book_title: str,
    chapter_number: int,
    chapter_title: str,
    outline: str,
    previous_summaries: List[Dict],
    chapter_notes: Optional[str] = None,
) -> str:
    """
    Generate a full chapter with context from previous chapters.
    """
    # Build context from previous chapter summaries
    context = ""
    if previous_summaries:
        context = "CONTEXT FROM PREVIOUS CHAPTERS:\n"
        for s in previous_summaries:
            context += f"Chapter {s['chapter_number']} - {s['title']}:\n{s['summary']}\n\n"

    notes_section = ""
    if chapter_notes:
        notes_section = f"\nEDITOR'S SPECIFIC NOTES FOR THIS CHAPTER:\n{chapter_notes}\n"

    prompt = f"""You are a professional book author writing a book titled "{book_title}".

FULL BOOK OUTLINE:
{outline}

{context}
{notes_section}

Now write Chapter {chapter_number}: "{chapter_title}"

Requirements:
- Write 50-100 words
- Maintain consistency with the book's theme and previous chapters
- Use engaging, professional prose
- Include clear section breaks if needed
- Start with "Chapter {chapter_number}: {chapter_title}" as the heading

Write the full chapter now:"""

    response = client.models.generate_content(model=MODEL_ID, contents=prompt)
    return response.text


def generate_chapter_summary(chapter_title: str, chapter_content: str) -> str:
    """
    Generate a concise summary of a chapter for context chaining.
    """
    prompt = f"""Summarize the following book chapter in 3-5 sentences. 
This summary will be used as context for writing future chapters.
Be concise but capture the key events, ideas, and character developments.

Chapter: {chapter_title}

Content:
{chapter_content[:3000]}  

Summary:"""

    response = client.models.generate_content(model=MODEL_ID, contents=prompt)
    return response.text


def extract_chapter_titles_from_outline(outline: str) -> List[Dict]:
    """
    Parse chapter titles from the generated outline.
    Returns list of {chapter_number, title} dicts.
    """
    prompt = f"""From the following book outline, extract ONLY the chapter titles.
Return them as a numbered list like:
1. Chapter Title Here
2. Another Chapter Title
3. ...

Do NOT include Introduction or Conclusion. Only numbered chapters.

Outline:
{outline}

Chapter list:"""

    response = client.models.generate_content(model=MODEL_ID, contents=prompt)
    lines = response.text.strip().split("\n")
    chapters = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        # Try to parse "1. Title" or "Chapter 1: Title"
        import re
        match = re.match(r"(\d+)[.\):\-\s]+(.+)", line)
        if match:
            num = int(match.group(1))
            title = match.group(2).strip()
            # Remove "Chapter X:" prefix if present
            title = re.sub(r"^Chapter\s+\d+[:\-\s]+", "", title, flags=re.IGNORECASE).strip()
            chapters.append({"chapter_number": num, "title": title})
    return chapters
