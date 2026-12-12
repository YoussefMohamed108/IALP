-- Split website (Vercel light API + AI on the owner's PC): bring the private
-- ialp schema up to the current ORM and add the AI-backend heartbeat table.
-- Additive only. Applied to project ixkrbocebdkdnbijjaxf on 2026-12-12.
SET search_path TO ialp, public;

ALTER TABLE users ADD COLUMN IF NOT EXISTS is_advisor BOOLEAN DEFAULT FALSE NOT NULL;
ALTER TABLE ai_job_attachments ADD COLUMN IF NOT EXISTS is_retained BOOLEAN DEFAULT TRUE NOT NULL;
ALTER TABLE cloud_ai_settings ADD COLUMN IF NOT EXISTS vision_provider VARCHAR(20) DEFAULT 'auto' NOT NULL;
ALTER TABLE cloud_ai_settings ADD COLUMN IF NOT EXISTS local_vision_model VARCHAR(200) DEFAULT '' NOT NULL;

CREATE TABLE IF NOT EXISTS personal_ai_settings (
    user_id INTEGER NOT NULL PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    enabled BOOLEAN NOT NULL,
    text_model VARCHAR(100) NOT NULL,
    vision_model VARCHAR(100) NOT NULL,
    vision_provider VARCHAR(20) NOT NULL,
    local_vision_model VARCHAR(200) NOT NULL,
    api_key_encrypted TEXT,
    updated_by_id INTEGER REFERENCES users (id),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_personal_ai_settings_updated_by_id ON personal_ai_settings (updated_by_id);

CREATE TABLE IF NOT EXISTS ai_backend_status (
    id INTEGER NOT NULL PRIMARY KEY,
    public_url VARCHAR(255) NOT NULL,
    ready BOOLEAN NOT NULL,
    stage VARCHAR(160) DEFAULT '' NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);

-- Same deny-by-default posture as the other private tables: only the Python
-- API (database connection) reads/writes them; no Data API access.
ALTER TABLE personal_ai_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_backend_status ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON personal_ai_settings, ai_backend_status FROM PUBLIC, anon, authenticated;
