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
