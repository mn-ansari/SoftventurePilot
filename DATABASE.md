# SQLite schema contract

Use UUID primary keys unless specified. Store times as UTC ISO 8601 strings in one fixed format. Enable foreign keys on every connection, WAL on local disk and a bounded busy timeout.

| Table | Required data and constraints |
|---|---|
| accounts | id, provider, platform, external_id, author_kind, display_name, secret_ref, capabilities_json, checked_at. Unique provider and external_id |
| assets | id, sha256, private_path, mime, bytes, width, height, duration_ms, original_id optional |
| drafts | id, brief, language, source_asset_id optional, version, updated_at |
| revisions | id, draft_id, version, snapshot_json, approved_at, due_at, timezone, mode. Unique draft_id and version |
| deliveries | id, revision_id, account_id, state, next_run_at, lease_until, remote_id, permalink, error_code. Unique revision_id and account_id |
| attempts | id, delivery_id, phase, started_at, ended_at, outcome, safe_detail, provider_request_id |
| uploads | id, provider, owner_id, asset_id, remote_asset_id, state, expires_at. Scope reuse to provider and authorized owner |
| requests | idempotency_key primary key, body_hash, result_json, created_at |
| settings | key primary key, value_json. Include pause flag and optional approved profiles |

Index deliveries by state and next_run_at. Index attempts by delivery_id and started_at. Allow unknown provider fields to be null. Snapshots include per-target text, account identity, rendered asset hash, provider choices and posting time. Never include tokens.

Use conditional updates to acquire leases. A stale submission goes to reconciliation. Do not cascade-delete history when disconnecting an account. Back up before migrations and test restoration on a separate database.
