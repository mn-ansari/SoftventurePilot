# Instructions for coding agents

Read README.md, SPEC.md and the current milestone in ROADMAP.md first. Use PUBLISHING.md as the authority for delivery transitions and API.md for client contracts.

- Keep the first release single-owner and local. No paid APIs, public tunnels, scraping, password-based social login or browser automation.
- Start with fake providers and a controllable clock. Default to dry run. Never send real posts or upload real assets during automated tests.
- Keep provider-specific payloads in adapters. Validate against the linked official documentation before implementing a live operation. Record unsupported features in the dashboard.
- Use typed Python, explicit migrations, parameterized queries and UTC timestamps. Commit an example environment file with empty secret values only.
- Keep captions, account IDs, media hashes and timing in immutable approved revisions. Reapprove changes. Never give the language model credentials or publishing tools.
- Each milestone must include runnable setup instructions, tests and the result of running them. Add actual launch commands to README once entry points exist.
- Before handoff run pytest, Ruff checks, frontend lint, type checks and production build. Report skipped checks and unverified live integrations. Never claim a provider accepted a simulated request.
