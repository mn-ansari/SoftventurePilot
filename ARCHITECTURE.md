# Runtime architecture

The dashboard talks to a same-origin FastAPI service. Only the API and worker access private files and SQLite. The worker runs separately from web reloads.

```mermaid
flowchart TD
  A[Dashboard] --> B[FastAPI]
  B --> C[(SQLite)]
  B --> D[Private files]
  B --> E[Caption and media preparation]
  E --> D
  F[Single worker] --> C
  F --> D
  F --> G[Buffer adapter]
  F --> H[LinkedIn adapter]
  F --> I[Manual export]
  G --> J[Delivery results]
  H --> J
  I --> J
  J --> C
```

## Boundaries

- The preparation service returns proposed text and variants. It cannot send posts.
- Approval writes an immutable revision and destination rows in one transaction. SQLite is the durable queue. The timer only wakes the worker.
- Each adapter implements discover, validate, upload, submit and lookup. Return provider IDs, safe errors, retry advice and evidence of publication. Report unsupported lookup explicitly.
- Claim a row in a short transaction. Release the database lock before any network operation. Persist each phase before continuing.
- A manual export contains the chosen media, caption and destination instructions. The user records completion separately.
