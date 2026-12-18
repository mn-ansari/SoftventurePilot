# Local setup checklist

Use the install and launch commands in README. For the single-page account setup, follow [Connect real pages](README.md#connect-real-pages-on-port-8002). That command starts its own live-capable desk with dispatch paused. Leave the default simulation environment in place. The environment-based configuration below is an alternative for existing installations and direct LinkedIn.

1. Install Python, Node.js LTS and FFmpeg with FFprobe on PATH. Verify with `python --version`, `node --version`, `ffmpeg -version` and `ffprobe -version`.
2. Create a private data directory outside the web root. Restrict access to your OS account. Store the database, originals and rendered files there.
3. Install from the lockfiles, apply migrations and initialize the local owner password. The API serves the built dashboard.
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

## Buffer Free live verification

Use the Free organization with no purchased API credits. Buffer can spend prepaid credits after its request quota runs out. The application has no purchase or subscription flow. [Buffer rate limits and credits](https://developers.buffer.com/guides/api-limits.md)

1. In Buffer, connect the intended channels. Create a key with read access to the account, organizations, channels, posts and assets, and write access to posts and assets. In the local `.env`, set `BUFFER_TOKEN_REF=owner`. Run `uv run python -m bot.providers.connection store-key` and enter the key at its hidden prompt. The value is stored in the OS keyring.
2. Run `uv run python -m bot.providers.connection organizations`. Copy the chosen ID to `BUFFER_ORG_ID`. Run `uv run python -m bot.providers.connection channels`. Set `BUFFER_CHANNEL_IDS` to one to three comma-separated IDs that match the intended names and account types. These commands perform discovery only.
3. For a supervised live test, stop the simulation API and worker. Set `DRY_RUN=false` and initialize the separate live database and owner password using the two management commands in README. Restart the API and sign in. The session shows **Live publishing**. Use **Refresh permissions** to populate the destination list. Fresh live storage starts paused.
4. Prepare a new sample, verify its media, audience and caption for each named destination, and approve it in the live dashboard. Start the worker and resume dispatch when ready to send. Keep the laptop awake. Verify the visible post, playback, audience and link on the intended platform before recording a pass. Record reminders and manual exports separately.
5. To return to simulation, stop both processes, set `DRY_RUN=true` and restart. Live storage is under `DATA_DIR/buffer-live`. To disconnect, pause, revoke the key in Buffer settings and run `uv run python -m bot.providers.connection forget-key`.

Automatic eligibility depends on the discovered channel. Personal Instagram and Facebook Groups require a reminder-capable device or manual export. TikTok uses export for audience and interaction selection in the native app. A submitted Buffer post remains pending until a status lookup supplies evidence. [Buffer scheduling](https://developers.buffer.com/guides/posts-and-scheduling.html) · [TikTok metadata](https://developers.buffer.com/types/TikTokPostMetadataInput.html)

## LinkedIn author and authorization

1. Set `LINKEDIN_AUTHOR_URN` to the exact `urn:li:organization:NUMBER` or `urn:li:person:MEMBER_ID` and `LINKEDIN_AUTHOR_NAME` to the matching display name. The label is entered by the owner. Check the URN against the intended Page or member before approval. Leave the client and secret settings blank for manual export only. Leave all three Buffer settings blank for a LinkedIn-only installation. Changing the Buffer organization requires fresh storage.
2. For direct posting, register a LinkedIn app with OpenID Connect. Use `openid profile` plus `w_member_social` for a member, or `w_organization_social rw_organization_admin` for a Page. Page posts require approval of the organic share action for the signed-in member. Obtain the necessary developer access before enabling the route. Set `LINKEDIN_READ_POSTS=true` only with the corresponding approved read scope, `r_member_social` or `r_organization_social`. Without it, use Check publication and record the actual matching link yourself. Member images use export because a write grant alone cannot verify processing.
3. Set `LINKEDIN_CLIENT_ID`, a local keyring label in `LINKEDIN_SECRET_REF`, and the exact registered HTTPS redirect in `LINKEDIN_REDIRECT_URI`, for example `https://127.0.0.1:8975/linkedin/callback`. Choose an unused loopback port. If LinkedIn refuses that redirect or the required scopes, use manual export. The adapter uses `LINKEDIN_VERSION=202611`. Review [supported versions](https://learn.microsoft.com/en-us/linkedin/marketing/versioning) before changing it.

```powershell
uv run python -m bot.providers.linkedin store-secret
uv run python -m bot.providers.linkedin authorize
```

4. Open the displayed authorization link in your browser. After consent the browser will reach an unused local port and show a connection error. Paste the complete address from the address bar into the hidden terminal prompt within ten minutes. The command consumes the state once, checks the redirect, scopes and author, and stores the grant in the OS keyring. Clear the clipboard and close the tab. Never paste the callback into chat or a log.
5. Use the live startup in step 3 above. Refresh permissions. LinkedIn automatic posts are public. Review a sample, authorize it and check its actual destination and visibility. An authorization failure never substitutes another author. Pause and repeat authorization for expired grants. To disconnect, revoke the app in LinkedIn settings and run `uv run python -m bot.providers.linkedin disconnect` before removing the author configuration. Remove the app secret from the OS keyring when retiring the app.

## Optional local captions and profiles

Templates work offline. For suggestions, run Ollama with a model already installed locally, disable its cloud features and set `CAPTION_PROVIDER=ollama` and `OLLAMA_MODEL` to that local model name. Restart the API. Only a brief, language, contact link and local destination identifiers with platform limits go to the [loopback generation endpoint](https://docs.ollama.com/api/generate). A supplied caption takes precedence. Review generated text for accuracy. Missing, malformed and over-limit responses fall back to templates.

A profile requires a reviewed campaign with a confirmed automatic publication, original proportions and a photo or video. In Queue and history, select eligible accounts and confirm the real outcome before enabling. Choose a delay of 0–1440 minutes. Settings shows the exact fixed captions, accounts and required media type. Check the new file and disclosures before clicking Upload and publish. TikTok, reminders, manual completions and AI regeneration are excluded from profile reuse. Changing account capabilities invalidates the profile. Pause stops future sends. Disabling a profile leaves prior approvals in the queue, where unsent deliveries can be cancelled individually.
