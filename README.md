# SoftVentures social publishing bot

Upload a photo or short video once, check four previews and publish now or at a chosen time. The dashboard shows a separate result for each destination.

**Status** — Single-owner local application with a simulation and a separate connected desk. Install uv, Python 3.12, Node.js 24 LTS, FFmpeg and FFprobe. Run the following PowerShell commands from the project root.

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

Start the worker in a second terminal from the same directory. It checks for due work every 15 seconds.

```powershell
uv run python -m bot.worker
```

All seven milestones have local implementations. The default installation uses simulation. The Buffer and direct LinkedIn adapters have been exercised with mocked HTTP only. Each real destination still needs a supervised test using owner-approved content. See [account setup and optional features](SETUP.md) and [encrypted backup and restore](OPERATIONS.md).

### Connect real pages on port 8002

After the first installation and local password setup, run this command from the project folder.

```powershell
uv run python -m bot.desk
```

Open [Pages](http://127.0.0.1:8002/#connections) and sign in with the same local password. This command explicitly starts a live-capable workspace and its own worker. It leaves the original dry-run API, worker and `DRY_RUN` setting alone. Dispatch starts paused at every launch. Close the foreground command with Ctrl+C to stop both processes.

1. Open Buffer from **Pages**. In Buffer choose **+ New → Connect a New Channel** and approve the accounts on the network’s authorization screen. The [Buffer Free limit](https://support.buffer.com/articles/connecting-your-channels-to-buffer-HvWLgAJvL9) is three connected channels. Automatic publishing supports eligible Facebook Pages, professional Instagram accounts, and [LinkedIn personal profiles and company Pages](https://support.buffer.com/articles/using-linkedin-with-buffer-K7tRkGD3mH). The LinkedIn author you choose is fixed at approval. TikTok uses manual export.
2. Create a personal key in [Buffer settings → API](https://publish.buffer.com/settings/api) with `account:read`, `posts:read`, `posts:write`, `assets:read` and `assets:write`. Use an account with no purchased credits. Paste the key only into the local form and select **Verify and connect**. The key goes to the operating system keyring. Buffer keys cover all your organizations, so verify the organization name before saving.
3. Select an organization, click **Find pages**, check the page names and IDs, grant permission for the listed routes and choose **Save pages**. The initial selection binds this workspace to one organization.
4. Use **Composer** to prepare a harmless sample and approve the intended pages. Check **Queue** before choosing **Pages → Enable publishing → Enable live dispatch**. Due posts can go out immediately. Leave the computer awake. Confirm the actual page, content, playback and audience before relying on automatic delivery.
5. For future uploads with fixed copy, enable a profile from verified results in **Queue**, then use **Settings → Upload and publish**. Ordinary uploads stay drafts. To remove access, pause, choose **Disconnect Buffer**, then revoke the key in Buffer settings.

Live data stays in `DATA_DIR/connected-live`. Demo drafts and scheduled jobs never enter the live queue. The older environment-configured live mode in [SETUP.md](SETUP.md) is a separate workflow for direct LinkedIn and existing installations. Avoid approving the same content in multiple workspaces.

### Daily startup for simulation

After installation, start the API and worker from the two commands above. The pause switch persists across restarts. Check the most recent worker time under Settings. The worker needs to be running and the computer awake at the scheduled time. A missed first send over 15 minutes late waits for review.

Use Composer for individual review. The separate **Upload and publish** control appears only after you enable a profile in the history of a successful campaign. For a rehearsal, publish a simulated Facebook photo in original proportions, open its history, select Facebook, verify the result and enable the simulated profile. Simulation profiles never transfer to live storage.

## What can run for PKR 0 per month?

Use your existing laptop, internet connection and local storage. Captions use local templates. The intended Buffer Free allocation is a Facebook Page, professional Instagram account and TikTok account. Live TikTok uses manual export because the required audience and interaction controls are unavailable in Buffer's post input. The simulated LinkedIn company Page also demonstrates manual export. [Buffer Free plan](https://buffer.com/pricing) · [TikTok post fields](https://developers.buffer.com/types/TikTokPostMetadataInput.html)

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

Keep `DRY_RUN=true`. Upload a sample clip with the brief “Show how customers can book a salon appointment.” Choose all four simulated accounts, prepare the draft and inspect each preview. In the TikTok preview select an audience, review the interaction and commercial choices, and save. Schedule for a future 19:00 PKT, confirm the named destinations and resume dispatch. Expand the campaign in history. The separate worker records three simulated publications and one company Page manual export.

To run the same demonstration immediately against a controlled clock, build the dashboard, install the local test browser once with `uv run playwright install chromium`, then run `uv run pytest tests/test_dashboard.py`. On a machine with Google Chrome, setting `$env:PLAYWRIGHT_CHANNEL='chrome'` uses that installation. Run `uv run pytest` for the complete suite. Test databases and media are temporary. Browser traffic is restricted to the local test server.
