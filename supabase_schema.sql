

-- Enable UUID generation
CREATE EXTENSION IF NOT EXISTS "pgcrypto";


CREATE TABLE IF NOT EXISTS books (
  id                        UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  title                     TEXT NOT NULL,
  notes_on_outline_before   TEXT,               -- Editor notes BEFORE generating outline (REQUIRED)
  outline                   TEXT,               -- AI-generated outline
  notes_on_outline_after    TEXT,               -- Editor notes AFTER reviewing outline (optional)
  status_outline_notes      TEXT DEFAULT 'no'   -- 'yes' | 'no' | 'no_notes_needed'
    CHECK (status_outline_notes IN ('yes', 'no', 'no_notes_needed')),
  final_review_notes_status TEXT DEFAULT 'no'   -- 'yes' | 'no' | 'no_notes_needed'
    CHECK (final_review_notes_status IN ('yes', 'no', 'no_notes_needed')),
  book_output_status        TEXT DEFAULT 'pending',  -- 'pending' | 'outline_generated' | 'chapters_complete' | 'ready' | 'paused'
  created_at                TIMESTAMPTZ DEFAULT NOW(),
  updated_at                TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS chapters (
  id                    UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  book_id               UUID NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  chapter_number        INTEGER NOT NULL,
  title                 TEXT,
  content               TEXT,               -- Full chapter text
  summary               TEXT,               -- AI-generated summary (used for context chaining)
  chapter_notes_status  TEXT DEFAULT 'no'  -- 'yes' | 'no' | 'no_notes_needed'
    CHECK (chapter_notes_status IN ('yes', 'no', 'no_notes_needed')),
  chapter_notes         TEXT,               -- Editor notes for chapter regeneration
  status                TEXT DEFAULT 'pending',  -- 'pending' | 'draft' | 'approved'
  created_at            TIMESTAMPTZ DEFAULT NOW(),
  updated_at            TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE(book_id, chapter_number)
);


CREATE TABLE IF NOT EXISTS workflow_logs (
  id         UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  book_id    UUID REFERENCES books(id) ON DELETE CASCADE,
  stage      TEXT,       -- 'input' | 'outline' | 'chapter' | 'final'
  event      TEXT,       -- Human-readable event description
  created_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_books_updated_at
  BEFORE UPDATE ON books
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_chapters_updated_at
  BEFORE UPDATE ON chapters
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- INDEXES for performance

CREATE INDEX IF NOT EXISTS idx_chapters_book_id ON chapters(book_id);
CREATE INDEX IF NOT EXISTS idx_chapters_number ON chapters(book_id, chapter_number);
CREATE INDEX IF NOT EXISTS idx_logs_book_id ON workflow_logs(book_id);
CREATE INDEX IF NOT EXISTS idx_books_status ON books(book_output_status);

