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

## Implementation checks

Run the setup commands in README first. Use `uv run pytest`, `uv run ruff check .`, `uv run mypy`, `npm run lint --prefix apps/web`, `npm run typecheck --prefix apps/web` and `npm run build --prefix apps/web`.

- Phase 1 passed 2 tests covering fresh paused storage, offline discovery, session and CSRF protection, and refusal to open simulation storage in live mode. Lint, types and production build passed.
- Phase 2 passed all 5 tests with local FFmpeg and FFprobe. Upload a photo or video in Composer, choose a format, prepare the draft and select a destination to edit or regenerate its caption. Lint, types and production build passed.

## Local verification on 2026-12-17

Use [README](README.md) for installation and both launch commands. The final local suite passed 34 tests. Ruff, mypy, frontend lint, TypeScript and the production build passed. The fresh installation served the dashboard, required authentication for the API and started paused with four simulated destinations.

| Phase | Reproduce after installation | Verified locally |
|---|---|---|
| 3 | `uv run pytest tests/test_queue.py tests/test_dashboard.py` | Concurrent approval and claims, restart, missed schedules, manual export and four-target browser demonstration |
| 4 | `uv run pytest tests/test_buffer.py` | Mocked Buffer discovery, scoped uploads, delay handling, interrupted submission, reminders and pause |
| 5 | `uv run pytest tests/test_linkedin.py` | Mocked author checks, denial, image and multipart video transfers, lost response and status lookup |
| 6 | `uv run pytest tests/test_recovery.py` | Encrypted restore, reconciliation while paused, invalid passphrase and quota reset |
| 7 | `uv run pytest tests/test_recovery.py tests/test_dashboard.py` | Profile activation and explicit use, ordinary drafts, changed account invalidation and mocked local captions |

This Windows installation used Chrome and a new temporary directory because the existing pytest cache and default temporary folder were inaccessible. The equivalent full test command is below.

```powershell
$env:PLAYWRIGHT_CHANNEL = "chrome"
$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
uv run pytest -p no:cacheprovider --basetemp $testRoot
```

Live release checks remain open. No real OAuth grant, provider upload, post or local model inference was exercised. Follow [SETUP](SETUP.md) and record supervised evidence per destination as described in [ACCEPTANCE](ACCEPTANCE.md). Keep TikTok manual and verify LinkedIn separately for the selected author.

## Connected pages follow-up on 2026-12-17

Facebook feed post correction — The Buffer adapter now supplies the [Facebook post type](https://developers.buffer.com/types/FacebookPostMetadataInput.html). Run `uv run pytest tests/test_buffer.py` for payload, rejected submission and single-destination retry coverage. The full suite passed 42 tests, plus Ruff, mypy, frontend lint, TypeScript and production build. A local browser check with synthetic mixed results confirmed the status and retry controls. The corrected Facebook request still requires live owner verification.

LinkedIn profile update — The Buffer route supports both personal profiles and company Pages. Run `uv run pytest tests/test_buffer.py tests/test_connections.py` to check eligibility, explicit selection, author changes and mocked dispatch. The full suite passed 41 tests. Ruff, mypy, frontend lint, TypeScript and the production build passed. Live publishing remains unverified.

Start the [connected desk](README.md#connect-real-pages-on-port-8002) with `uv run python -m bot.desk`. The full suite now passes 37 tests, including `tests/test_connections.py` for consent, stale selection, mocked key storage, delivery isolation, removal of access and browser interaction at phone width. Ruff, mypy, frontend lint, type checking and the production build passed. The local port 8002 smoke test returned HTTP 200 for the dashboard and 401 for unsigned connection access. The new worker started paused with no connected accounts or deliveries. Live verification remains outstanding.
