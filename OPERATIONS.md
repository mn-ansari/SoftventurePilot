# Operator guide

## Before scheduling

Check that dry run is off for intentional live work, the queue is unpaused, account identities are correct and the laptop will stay awake. Review media rights, audience and promotional disclosures. Confirm that the scheduled time is in Pakistan time.

## Troubleshooting

When a campaign has mixed results, expand it in Queue. **Waiting for confirmation** means the worker will check the provider automatically. A rejected request has a destination-specific retry button. Retry only after addressing the cause. If the outcome is uncertain, check the actual destination and the provider queue first. Only enter a link to a matching published post. This records your own verification and does not send anything.

| Symptom | Action |
|---|---|
| Nothing happened at the scheduled time | Check worker heartbeat, pause flag, system clock and sleep history |
| Upload refused | Check asset scope, organization ID, file format and current limits |
| Buffer accepted but no post is visible | Check channel queue, reminder settings and provider status before retrying |
| LinkedIn rejects organization author | Verify Page role and app access. Use manual export until resolved |
| Connection expired | Reauthorize the same account and check pending destinations |
| Unknown result after crash | Search provider history by account, time and caption. Record any matching post ID |
| Free quota depleted | Hold affected jobs, show the reset time if known and offer export |

## Backup and recovery

Pause dispatch, let active requests settle and use the SQLite backup API for a consistent snapshot. Copy referenced files and configuration without secrets. Restore into a separate paused directory. Reconnect credentials, verify hashes and reconcile submitted or uncertain rows before resuming. Review provider changes monthly.

### Backup commands

For the connected desk on port 8002, pause it and stop `bot.desk`. Use `uv run python -m bot.manage backup .\connected.svbackup --connected`. For recovery into a new private parent directory, restore using `--into .\restored-data\connected-live` with that parent already created. Set `DATA_DIR=./restored-data`, initialize a local owner in dry-run mode, start `bot.desk` and reconnect the original organization from Pages. The archive excludes the keyring reference and grants. Review unresolved history before resuming.

Pause in the dashboard, wait for active sends to finish, then stop the worker and API. Use private storage with space for the database, media and temporary working copies. Keep the archive and passphrase separately. Use a new archive filename each time.

```powershell
uv run python -m bot.manage backup .\desk.svbackup
uv run python -m bot.manage restore .\desk.svbackup --into .\restored-data
```

The backup encrypts the SQLite snapshot and referenced files with AES-256-GCM and a scrypt-derived key. Sessions, owner credentials, upload references and automatic profiles are removed. Keep a private record of non-secret environment choices separately. Restore verifies authentication, database integrity and media hashes before installing the new directory. It refuses to overwrite an installation.

For a simulation restore, set `DATA_DIR=./restored-data` and `DRY_RUN=true`. For live recovery use a fresh private parent folder, for example `New-Item -ItemType Directory -Path .\restored-data` followed by restore with `--into .\restored-data\buffer-live`. Set `DATA_DIR=./restored-data`, restore the matching live configuration and reconnect credentials. Keep the original processes stopped. Run `uv run python -m bot.manage owner` to set a new local password, then start the API and worker from README.

The restored worker can check submitted IDs while paused. Previously queued and retrying work is marked uncertain because the source might have sent it after backup. Check provider history and pending queues by account, time, caption and reference. Record a matching permalink as owner verification. For an uncertain send with no remote ID, confirm absence only after ruling out publication and pending work. This closes the attempt. Reopen the draft to approve a new send. Resume is blocked while restored submitted or uncertain rows remain. A provider-accepted item without lookup or a confirmed link stays pending until verified.
