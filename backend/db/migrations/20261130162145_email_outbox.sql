CREATE TYPE email_delivery_status AS ENUM (
  'pending', 'queued', 'sending', 'retry', 'accepted', 'delivered',
  'bounced', 'complained', 'failed', 'expired', 'suppressed'
);
CREATE TABLE email_outbox (
  id VARCHAR(128) PRIMARY KEY,
  recipient VARCHAR(254) NOT NULL,
  template VARCHAR(64) NOT NULL,
  subject TEXT NOT NULL,
  context JSONB NOT NULL DEFAULT '{}'::jsonb,
  status email_delivery_status NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  provider_id VARCHAR(128) UNIQUE,
  last_error VARCHAR(128),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL,
  accepted_at TIMESTAMPTZ,
  delivered_at TIMESTAMPTZ,
  next_attempt_at TIMESTAMPTZ,
  provider_event_at TIMESTAMPTZ
);
CREATE INDEX email_outbox_dispatch_idx ON email_outbox (updated_at)
  WHERE status IN ('pending', 'queued', 'sending', 'retry');
CREATE INDEX email_outbox_recipient_idx ON email_outbox (recipient, created_at DESC);
ALTER TABLE email_outbox ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON email_outbox FROM PUBLIC;
COMMENT ON TABLE email_outbox IS 'Backend-only transactional email intents and delivery audit. Redis handles delivery leases.';
