export type Account = {
  id: string;
  display_name: string;
  platform: string;
  author_kind: string;
  checked_at: string;
  capabilities: { route: string; reason: string; caption_limit: number };
};
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  csrf = "",
  key?: string,
): Promise<T> {
  const form = body instanceof FormData;
  const headers: Record<string, string> = { "X-CSRF-Token": csrf };
  if (!form && body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch("/api/v1" + path, {
    method,
    headers,
    credentials: "same-origin",
    cache: "no-store",
    body: form ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok)
    throw new Error(
      result.message || "The local service could not complete the request.",
    );
  return result as T;
}
