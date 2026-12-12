# Local setup checklist

These are prerequisites for the future application. The documentation archive alone cannot start a server.

1. Install Python, Node.js LTS and FFmpeg with FFprobe on PATH. Verify with `python --version`, `node --version`, `ffmpeg -version` and `ffprobe -version`.
2. Create a private data directory outside the web root. Restrict access to your OS account. Store the database, originals and rendered files there.
3. After implementation, install dependencies from the project's lockfiles, apply migrations and initialize an owner account. Start the API, dashboard and a single worker in dry-run mode.
4. Complete the simulated demonstration in README. Check that no network requests reach social providers.
5. Follow PLATFORMS.md to connect real accounts. Test read-only discovery, then use one explicitly approved test post per destination. Check actual visibility before enabling automation.

## Proposed local configuration

```dotenv
APP_TIMEZONE=Asia/Karachi
DATA_DIR=./private-data
DRY_RUN=true
PUBLISHING_PAUSED=true
CAPTION_PROVIDER=template
BUFFER_ORG_ID=
BUFFER_TOKEN_REF=
LINKEDIN_CLIENT_ID=
LINKEDIN_SECRET_REF=
LINKEDIN_REDIRECT_URI=
LINKEDIN_AUTHOR_URN=
```

Resolve secret references through the operating system keyring. Register the exact OAuth callback accepted by LinkedIn. Keep test and live databases separate. Disabling dry run must never replay simulated jobs. Clear pause only after inspecting the live queue.
