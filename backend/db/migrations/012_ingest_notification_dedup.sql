ALTER TABLE ingest_jobs
  ADD COLUMN IF NOT EXISTS notification_sent_at TIMESTAMPTZ;
