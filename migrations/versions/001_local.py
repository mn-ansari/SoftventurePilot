"""Initialize local storage."""

from alembic import op

revision = "001_local"
down_revision = None


def upgrade() -> None:
    for statement in (
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL)",
        """CREATE TABLE accounts (
            id TEXT PRIMARY KEY, provider TEXT NOT NULL, platform TEXT NOT NULL,
            external_id TEXT NOT NULL, author_kind TEXT NOT NULL, display_name TEXT NOT NULL,
            secret_ref TEXT, capabilities_json TEXT NOT NULL, checked_at TEXT NOT NULL,
            UNIQUE(provider, external_id))""",
        """CREATE TABLE sessions (digest TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires_at TEXT NOT NULL)""",
        """CREATE TABLE assets (id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, private_path TEXT NOT NULL,
            mime TEXT NOT NULL, bytes INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
            duration_ms INTEGER, original_id TEXT REFERENCES assets(id), variant TEXT NOT NULL,
            UNIQUE(sha256,variant,original_id))""",
        """CREATE TABLE drafts (id TEXT PRIMARY KEY, brief TEXT NOT NULL, language TEXT NOT NULL,
            source_asset_id TEXT REFERENCES assets(id), version INTEGER NOT NULL, updated_at TEXT NOT NULL,
            content_json TEXT NOT NULL)""",
        """CREATE TABLE revisions (id TEXT PRIMARY KEY, draft_id TEXT NOT NULL REFERENCES drafts(id),
            version INTEGER NOT NULL, snapshot_json TEXT NOT NULL, approved_at TEXT NOT NULL,
            due_at TEXT NOT NULL, timezone TEXT NOT NULL, mode TEXT NOT NULL,
            UNIQUE(draft_id,version))""",
        """CREATE TRIGGER revision_update BEFORE UPDATE ON revisions BEGIN
            SELECT RAISE(ABORT,'approved revisions are immutable'); END""",
        """CREATE TRIGGER revision_delete BEFORE DELETE ON revisions BEGIN
            SELECT RAISE(ABORT,'approved revisions are immutable'); END""",
        """CREATE TABLE deliveries (id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES revisions(id),
            account_id TEXT NOT NULL REFERENCES accounts(id), state TEXT NOT NULL, next_run_at TEXT NOT NULL,
            lease_until TEXT, remote_id TEXT, permalink TEXT, error_code TEXT, updated_at TEXT NOT NULL,
            UNIQUE(revision_id,account_id))""",
        """CREATE TABLE attempts (id TEXT PRIMARY KEY, delivery_id TEXT NOT NULL REFERENCES deliveries(id),
            phase TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, outcome TEXT, safe_detail TEXT,
            provider_request_id TEXT)""",
        """CREATE TABLE uploads (id TEXT PRIMARY KEY, provider TEXT NOT NULL, owner_id TEXT NOT NULL,
            asset_id TEXT NOT NULL REFERENCES assets(id), remote_asset_id TEXT, state TEXT NOT NULL,
            expires_at TEXT)""",
        """CREATE TABLE requests (idempotency_key TEXT PRIMARY KEY, body_hash TEXT NOT NULL,
            result_json TEXT NOT NULL, created_at TEXT NOT NULL)""",
        "CREATE INDEX due_work ON deliveries(state,next_run_at)",
        "CREATE INDEX history ON attempts(delivery_id,started_at)",
        """INSERT INTO settings VALUES ('paused','true')""",
    ):
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore the pre-migration backup to roll back.")
