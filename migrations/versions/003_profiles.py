"""Require new owner approval when a profile destination changes."""

from alembic import op

revision = "003_profiles"
down_revision = "002_review"


def upgrade() -> None:
    op.execute("""CREATE TRIGGER disable_profile AFTER UPDATE ON accounts
        WHEN OLD.provider != NEW.provider OR OLD.platform != NEW.platform
          OR OLD.external_id != NEW.external_id OR OLD.author_kind != NEW.author_kind
          OR OLD.display_name != NEW.display_name OR OLD.capabilities_json != NEW.capabilities_json
        BEGIN
          DELETE FROM settings WHERE key='profile' AND EXISTS (
            SELECT 1 FROM json_each(value_json,'$.accounts') WHERE key=NEW.id
          );
        END""")


def downgrade() -> None:
    op.execute("DROP TRIGGER disable_profile")
