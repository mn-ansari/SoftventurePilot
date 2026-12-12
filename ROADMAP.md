# Implementation milestones

| Phase | Deliverable | Exit check |
|---|---|---|
| 1 | Local project, migrations, owner session, fake adapters | Fresh install starts paused with zero external calls |
| 2 | File inspection, previews and editable captions | Photo and video both work without AI credentials |
| 3 | Immutable approval, durable queue and history | Double-click and restart tests pass |
| 4 | Buffer discovery, upload and publishing | Verify each connected destination with owner-approved content |
| 5 | LinkedIn author selection, media upload and manual export | A blocked Page never becomes a personal post |
| 6 | Recovery, quotas, pause and backups | Simulated failures and restore tests pass |
| 7 | Optional hands-off profile and local AI | Only approved profiles can bypass individual review |

## Suggested repository layout

- apps/web — dashboard, previews and browser tests
- apps/api — FastAPI routes, sessions and validation
- bot/core — revisions, scheduling, states and policies
- bot/providers — fake, Buffer, LinkedIn and manual adapters
- bot/media — inspection and rendering
- migrations and tests — schema history, fixtures and recovery scenarios

Start with phases 1–3 before requesting live credentials. Keep the manual route available throughout development.
