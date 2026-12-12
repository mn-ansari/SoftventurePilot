# Operator guide

## Before scheduling

Check that dry run is off for intentional live work, the queue is unpaused, account identities are correct and the laptop will stay awake. Review media rights, audience and promotional disclosures. Confirm that the scheduled time is in Pakistan time.

## Troubleshooting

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
