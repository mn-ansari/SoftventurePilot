# Acceptance tests

Run with synthetic media, fake providers and a controlled clock unless explicitly marked live.

| ID | Scenario | Expected result |
|---|---|---|
| 01 | Start without credentials | Dry run works. No external calls |
| 02 | Upload a renamed executable or broken MP4 | Reject before rendering |
| 03 | Prepare a portrait photo and silent video | Correct orientation, no forced crop or invented audio |
| 04 | Local AI unavailable | Templates and manual editing remain usable |
| 05 | Edit one caption and regenerate another | First edit remains intact |
| 06 | Schedule 19:00 PKT | No dispatch before 14:00 UTC |
| 07 | Double-click approval and run two worker claims | One revision and one claim per destination |
| 08 | Three successes and a LinkedIn Page denial | Partial result, export available, no personal post |
| 09 | Remote creation succeeds but response is lost | Uncertain state, no automatic duplicate |
| 10 | Provider returns 429 with a delay | Respect delay and preserve other destinations |
| 11 | Restart 40 minutes late | Needs action, no surprise post |
| 12 | Instagram personal account or unsupported TikTok media | Reminder or export, never false success |
| 13 | Change approved file or destination | Stop and require fresh approval |
| 14 | Pause during media preparation | No later submission until resumed |
| 15 | Switch from test to live | No simulated job is replayed |
| 16 | Inspect logs and frontend responses | No token, upload URL or private path exposed |
| 17 | Restore backup while paused | History survives and old submissions are reconciled |
| 18 | Enable hands-off profile and upload from ordinary composer | Ordinary upload stays a draft |

**Live release check** — With explicit approval, publish a harmless sample to each enabled account. Verify the real destination, audience, caption, playback and link. Record date and evidence. Mark unsupported formats as manual. Do not announce four-platform automation until all four intended accounts pass.
