# Security and privacy

- Bind to loopback by default. Use an authenticated owner session, HttpOnly cookies, SameSite protection, origin validation and CSRF tokens. Require HTTPS before enabling remote access.
- Use provider authorization pages. Validate single-use OAuth state and exact redirect URIs. Request minimal scopes. Store credentials in the OS keyring. Disconnect by revoking supported grants and clearing local references.
- Never expose secrets in frontend variables, logs, screenshots, test fixtures or prompts. Redact authorization headers, callback codes, signed URLs and raw provider responses.
- Keep private media outside the served directory. Check access on every preview and export. Reject arbitrary remote URL imports. Restrict outbound requests to documented provider flows.
- Treat uploaded media and generated text as untrusted input. Render captions as text. Run decoders with resource limits and without shell interpolation.
- Upload only approved content to live providers. Confirm usage rights and commercial disclosures. Deleting local copies does not remove provider copies. Buffer documents that completed uploads cannot be deleted through its upload service.
- Suggested retention is 30 days for completed local media and 90 days for sanitized events. Keep unresolved assets and explicit owner saves. Encrypt backups and test restoration.
