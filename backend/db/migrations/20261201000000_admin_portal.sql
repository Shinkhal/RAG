CREATE TABLE IF NOT EXISTS rag_admin_accounts (
    id VARCHAR PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    email VARCHAR(254) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'viewer'
        CHECK (role IN ('superadmin', 'support', 'viewer')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    totp_secret VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS rag_admin_sessions (
    token_hash VARCHAR(64) PRIMARY KEY,
    admin_id VARCHAR NOT NULL REFERENCES rag_admin_accounts(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    ip VARCHAR(64),
    user_agent VARCHAR(512),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rag_admin_sessions_admin_id ON rag_admin_sessions(admin_id);
CREATE INDEX IF NOT EXISTS ix_rag_admin_sessions_expires_at ON rag_admin_sessions(expires_at);

CREATE TABLE IF NOT EXISTS rag_admin_audit_logs (
    id VARCHAR PRIMARY KEY,
    admin_id VARCHAR REFERENCES rag_admin_accounts(id) ON DELETE SET NULL,
    action VARCHAR(120) NOT NULL,
    resource_type VARCHAR(80) NOT NULL,
    resource_id VARCHAR(255),
    before JSONB,
    after JSONB,
    ip VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rag_admin_audit_logs_admin_id ON rag_admin_audit_logs(admin_id);
CREATE INDEX IF NOT EXISTS ix_rag_admin_audit_logs_created_at ON rag_admin_audit_logs(created_at);

CREATE TABLE IF NOT EXISTS rag_app_settings (
    key VARCHAR(120) PRIMARY KEY,
    value JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_by VARCHAR REFERENCES rag_admin_accounts(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
