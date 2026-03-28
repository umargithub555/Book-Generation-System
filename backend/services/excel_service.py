"""
Excel Input Service - Read book data from Excel/CSV files
"""
import os
import pandas as pd
from typing import List, Dict, Optional


def read_excel_input(filepath: str) -> List[Dict]:
    """
    Read book input data from an Excel file.
    
    Expected columns:
    - title (required)
    - notes_on_outline_before (required to trigger outline generation)
    - notes_on_outline_after (optional)
    - status_outline_notes (yes/no/no_notes_needed)
    - chapter_notes_status (yes/no/no_notes_needed)
    - chapter_notes (optional)
    - final_review_notes_status (yes/no/no_notes_needed)
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Input file not found: {filepath}")

    # Skip the second row (index 1) which contains human-readable labels
    if filepath.endswith(".csv"):
        df = pd.read_csv(filepath)
    else:
        df = pd.read_excel(filepath, skiprows=[1])

    # Normalize column names
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    rows = []
    for _, row in df.iterrows():
        book = {}
        for col in df.columns:
            val = row.get(col)
            if pd.isna(val):
                book[col] = None
            else:
                book[col] = str(val).strip() if val else None
        rows.append(book)

    return rows


def read_single_book(filepath: str, row_index: int = 0) -> Optional[Dict]:
    """Read a single book row from the Excel file."""
    rows = read_excel_input(filepath)
    if row_index < len(rows):
        return rows[row_index]
    return None
