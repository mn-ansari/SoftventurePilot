# Technology choices

| Component | Choice | Reason |
|---|---|---|
| Dashboard | Next.js with TypeScript | Responsive previews and forms |
| HTTP service | Python 3.11+ and FastAPI | Typed validation and media workflows |
| State | SQLite, SQLAlchemy and Alembic | Local transactions and migrations |
| Scheduling | APScheduler in one worker | Periodically claim due rows from SQLite |
| Media | Pillow, FFprobe and FFmpeg | Inspect, resize and transcode locally |
| Captions | Templates, optional local Ollama | Works without a cloud AI key |
| Providers | HTTPX and a tus client | GraphQL, REST and resumable uploads |
| Verification | pytest, fake clock, mocked HTTP and Playwright | Reproducible offline tests |

Pin compatible versions in lockfiles after the first clean installation. Use a supported Node.js LTS compatible with the chosen Next.js release. Do not require Redis, Docker, n8n, a GPU or hosted storage. Account for disk, electricity and bandwidth on the existing machine.
