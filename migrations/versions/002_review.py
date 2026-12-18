"""Invalidate stale previews when a destination or its capabilities change."""

from alembic import op

revision = "002_review"
down_revision = "001_local"


def upgrade() -> None:
    op.execute("""CREATE TRIGGER account_review AFTER UPDATE ON accounts
        WHEN OLD.provider != NEW.provider OR OLD.platform != NEW.platform
          OR OLD.external_id != NEW.external_id OR OLD.author_kind != NEW.author_kind
          OR OLD.display_name != NEW.display_name OR OLD.capabilities_json != NEW.capabilities_json
        BEGIN
          UPDATE drafts SET version=version+1, updated_at=NEW.checked_at
          WHERE EXISTS (SELECT 1 FROM json_each(content_json,'$.account_ids') WHERE value=NEW.id);
        END""")


def downgrade() -> None:
    op.execute("DROP TRIGGER account_review")
