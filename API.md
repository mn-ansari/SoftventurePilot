# HTTP contract

All routes below use /api/v1 and an authenticated owner session. Use JSON except for file transfer. Require CSRF protection on mutations. Return opaque IDs, never filesystem paths.

| Method and route | Input | Result |
|---|---|---|
| GET /accounts | None | Destination IDs, names, capabilities and connection health |
| POST /accounts/refresh | Selected account IDs | Updated permissions and limits |
| POST /assets | Multipart file | 201 with asset ID and inspected metadata |
| POST /drafts | Brief, language, optional asset ID and account IDs | 201 with draft ID and version |
| POST /drafts/{id}/prepare | Version and selected targets | 202 with preparation ID |
| GET /drafts/{id} | None | Version, previews, preparation status and blockers |
| PATCH /drafts/{id} | Version and per-target edits | Updated version and validation |
| POST /drafts/{id}/approve | Current version, explicit targets and timing | 202 with revision and delivery IDs |
| GET /revisions/{id} | None | Per-target states, links and safe errors |
| POST /deliveries/{id}/retry | Reason | Requeue only eligible failures |
| POST /deliveries/{id}/cancel | None | Cancel unsent work or report conflict |
| GET /deliveries/{id}/export | None | Private caption and media download |
| POST /deliveries/{id}/confirm | Optional permalink | Record manual completion |
| POST /settings/pause | Boolean paused | Effective worker pause state |
| GET /revisions | None | Newest campaigns, per-target attempts and eligible actions |
| POST /deliveries/{id}/manual | Empty object | Switch eligible unsent work awaiting action to export |
| POST /deliveries/{id}/reconcile | outcome found and permalink, or outcome absent | Record owner confirmation or close an uncertain attempt without sending |
| GET /settings/profile | None | Active profile, worker heartbeat, reported limits and restore status |
| POST /settings/profile | revision_id, account_ids, delay_minutes, verified true | Enable or replace one verified profile |
| DELETE /settings/profile | None | Disable profile use for future uploads |
| POST /profile/publish | profile_id, asset_id, rights_and_content_checked true, Idempotency-Key header | 202 with new immutable revision and delivery IDs |

## Approval example

```json
{
  "version": 3,
  "account_ids": ["fb-page-1", "ig-business-1", "tt-1", "li-org-1"],
  "scheduled_at": "2027-01-15T19:00:00+05:00",
  "timezone": "Asia/Karachi",
  "allow_manual_export": ["li-org-1"]
}
```

Use null for immediate dispatch. Require an Idempotency-Key header on approval and retry. Replaying the same body returns the original result. Changed body with the same key or a stale version returns 409. Reject unsupported destinations with 422 unless an explicit manual route is valid. Return 413 for oversized uploads and 429 with retry guidance for throttling. Errors include code, message, target and request ID.

## Connected desk

Only the separate port 8002 application exposes these owner-authenticated routes. It uses its own session cookie and the same origin and CSRF checks. The session reports `connected_desk=true`. The API returns a new generation identifier when permissions change. To resume on this desk, include the current generation in the pause request. Pausing always works without it.

| Method and route | Input | Result |
|---|---|---|
| GET /connections | None | Paused state, heartbeat, organization choices, selected channel IDs and generation |
| POST /connections/buffer | Personal key in JSON field key | Verify account read access, save in OS keyring, return safe connection status |
| POST /connections/discover | org, generation | Page identities, eligibility, reasons and review ID |
| POST /connections/select | org, generation, review, channels and consent | Recheck identity and route, save one to three destinations while paused |
| DELETE /connections/buffer | generation query parameter | Remove local key, disable profile and hold unsent work while paused |

Disconnecting cannot recall a submission. The owner revokes the API key separately at Buffer.
