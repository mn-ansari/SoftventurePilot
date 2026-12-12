# SoftVentures social publishing bot

Upload a photo or short video once, check four previews and publish now or at a chosen time. The dashboard shows a separate result for each destination.

**Status** — Local dry-run application. The dashboard and API share one loopback address. Install uv, Python 3.12, Node.js 24 LTS, FFmpeg and FFprobe. Run the following PowerShell commands from the project root.

```powershell
uv sync --locked
npm ci --prefix apps/web
npm run build --prefix apps/web
Copy-Item .env.example .env # first installation only
uv run python -m bot.manage migrate
uv run python -m bot.manage owner
uv run uvicorn apps.api.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open http://127.0.0.1:8000 and sign in with the local password you set. Dispatch starts paused. Keep the private data directory on local disk with access restricted to your OS account.

## What can run for PKR 0 per month?

Use your existing laptop, internet connection and local storage. Run Python and SQLite locally. Captions work from templates without an AI subscription. Connect Facebook Page, professional Instagram and TikTok through Buffer Free. Use LinkedIn's member integration separately for a personal profile. A company Page needs appropriate organization access. If that is unavailable, export the company post for manual publishing. Never substitute a personal profile.

Free quotas, account eligibility and media restrictions apply. The laptop must be awake for locally scheduled work. Test each destination before relying on unattended posting. No paid fallback is authorized.

## Document map

| Task | Read |
|---|---|
| Define the product and dashboard | [Requirements](SPEC.md) · [Screens](DASHBOARD.md) |
| Set up the laptop and accounts | [Setup](SETUP.md) · [Platform connections](PLATFORMS.md) |
| Build the application | [Agent instructions](AGENTS.md) · [Stack](TECH-STACK.md) · [Architecture](ARCHITECTURE.md) |
| Implement storage and requests | [Database](DATABASE.md) · [HTTP contract](API.md) |
| Prepare content | [Captions](CAPTIONS.md) · [Media](MEDIA.md) |
| Publish reliably | [Delivery states](PUBLISHING.md) · [Security](SECURITY.md) |
| Test and maintain | [Milestones](ROADMAP.md) · [Acceptance tests](ACCEPTANCE.md) · [Operations](OPERATIONS.md) · [Official references](SOURCES.md) |

## First demonstration

Use a sample clip and the brief “Show how customers can book a salon appointment.” Select four simulated accounts. Schedule for 7 PM Karachi time. Simulate three successful publications and one company Page permission failure. Verify that only the company post offers manual export and that retrying cannot duplicate the other three.
