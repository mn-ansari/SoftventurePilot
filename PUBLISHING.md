# Scheduling and delivery

Use Asia/Karachi for display. Store UTC. For example, 19:00 PKT is 14:00 UTC on the same date. Reject past schedules. A worker wakes every 15 seconds and claims due rows when publishing is enabled.

| State | Next action |
|---|---|
| queued | Claim atomically and check account, media, pause flag and approval |
| uploading | Upload or reuse a valid scoped asset. Resume interrupted transfers safely |
| submitting | Persist intent before the post creation request |
| submitted | Provider accepted the request. Reconcile status without resending |
| published | Provider confirmed publication. Preserve ID and link if supplied |
| retry_wait | Wait for next_run_at before retrying a known safe operation |
| needs_action | Show reminder, manual export, expired login or missed schedule |
| uncertain | Submission may have succeeded. Reconcile before any new attempt |
| failed | Known rejection. Show corrective action |
| cancelled | Terminal for work cancelled before submission |
| confirmed_manual | Owner reported completion. Keep distinct from provider verification |

## Recovery rules

- When the laptop wakes within 15 minutes of a missed local schedule, run the approved job. Beyond that window ask the owner to reschedule or publish now. Apply this rule to initial dispatch only.
- Retry safe transient failures after 1, 5 and 15 minutes with jitter. Respect a longer Retry-After. Stop after three retries. Pause on quota exhaustion, invalid permissions or revoked tokens.
- On timeout after submission, ambiguous server error or stale submitting lease, mark uncertain. Check provider history or ask the owner to verify. An internal idempotency key alone cannot guarantee exactly-once external posting.
- On confirmed success, never retry that target. Aggregate mixed results as partial. Do not treat a reminder, an upload or a returned queue ID as publication.
- A pause stops future sends. It cannot retract a request already sent. Editing scheduled content requires cancellation of unsent rows and a new approval only for remaining targets.
