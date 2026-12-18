"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "./client";
import { Icon } from "./visual";
import { Network } from "./network";
import type { Draft } from "./composer";

export function Approval({
  draft,
  csrf,
  dry,
  paused,
  back,
}: {
  paused: boolean;
  back: () => void;
  draft: Draft;
  csrf: string;
  dry: boolean;
}) {
  const [selected, setSelected] = useState<string[]>(
    draft.previews.filter((p) => !p.blockers.length).map((p) => p.account_id),
  );
  const [schedule, setSchedule] = useState(false);
  const [time, setTime] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [message, setMessage] = useState("");
  const request = useRef({ body: "", key: "" });
  const chosen = draft.previews.filter((p) => selected.includes(p.account_id));
  const manual = chosen.filter((p) => p.route === "manual");
  async function approve(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = {
      version: draft.version,
      account_ids: selected,
      scheduled_at: time ? time + ":00+05:00" : null,
      timezone: "Asia/Karachi",
      allow_manual_export: manual.map((p) => p.account_id),
    };
    const encoded = JSON.stringify(body);
    if (request.current.body !== encoded)
      request.current = { body: encoded, key: crypto.randomUUID() };
    setBusy(true);
    try {
      await api(
        "/drafts/" + draft.id + "/approve",
        "POST",
        body,
        csrf,
        request.current.key,
      );
      setDone(true);
      window.scrollTo(0, 0);
      setMessage((dry ? "Simulation" : "Live revision") + " approved.");
      window.dispatchEvent(new Event("queue-update"));
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (done)
    return (
      <div className="card empty">
        <Icon name="check" size={32} />
        <h2 role="status">{message}</h2>
        {paused && (
          <p>
            Publishing is paused. Your approved posts will wait in the queue.
          </p>
        )}
        <a href="#history" className="primary">
          View queue <Icon name="arrow" />
        </a>
      </div>
    );
  const sends = chosen.length - manual.length;
  const outcomes = [
    sends ? sends + (dry ? " simulated post" : " live delivery") : "",
    manual.length
      ? manual.length + " manual export" + (manual.length === 1 ? "" : "s")
      : "",
  ].filter(Boolean);
  if (sends > 1)
    outcomes[0] = sends + (dry ? " simulated posts" : " live deliveries");
  return (
    <form className="card approval" onSubmit={approve}>
      <h2>Confirm destinations</h2>
      <fieldset disabled={busy || done}>
        {draft.previews.map((p) => (
          <div key={p.account_id} className="approvalRow">
            <label>
              <input
                type="checkbox"
                checked={selected.includes(p.account_id)}
                disabled={!!p.blockers.length}
                onChange={(e) =>
                  setSelected((prev) =>
                    e.target.checked
                      ? [...prev, p.account_id]
                      : prev.filter((id) => id !== p.account_id),
                  )
                }
              />{" "}
              <Network name={p.platform} />
              {p.platform} · {p.name} ({p.author_kind}) · {p.route}
            </label>
            <p className="caption">{p.caption}</p>
            {p.blockers.length > 0 && <small>{p.blockers.join(" ")}</small>}
          </div>
        ))}

        <label>
          <input
            type="checkbox"
            checked={schedule}
            onChange={(e) => {
              setSchedule(e.target.checked);
              setTime("");
            }}
          />{" "}
          Schedule for later
        </label>
        {schedule && (
          <label>
            Schedule in Pakistan time (PKT)
            <input
              required
              type="datetime-local"
              value={time}
              onChange={(e) => setTime(e.target.value)}
            />
          </label>
        )}
        {paused && (
          <p>Publishing is paused. Approved posts will wait in the queue.</p>
        )}
        {time && <p>Keep the laptop awake with the local worker running.</p>}
        <label>
          <input type="checkbox" required /> I confirm media rights, disclosure
          choices and the saved captions for these destinations.
        </label>
        <div className="actions">
          <button className="quiet" type="button" onClick={back}>
            Back to preview
          </button>
          <button disabled={!chosen.length}>
            {schedule
              ? "Schedule"
              : paused || dry || !sends
                ? "Approve"
                : "Publish now ·"}{" "}
            {outcomes.join(" and ")}
          </button>
        </div>
      </fieldset>
      <p role="status">{message}</p>
    </form>
  );
}

type Delivery = {
  id: string;
  state: string;
  error_code: string | null;
  updated_at: string;
  exportable: boolean;
  can_export: boolean;
  route: string;
  profile_eligible: boolean;
  account_id: string;
  remote_id: string | null;
  caption: string;
  next_run_at: string;
  retryable: boolean;
  cancellable: boolean;
  permalink: string | null;
  identity: {
    display_name: string;
    platform: string;
    author_kind: string;
    provider: string;
  };
  attempts: {
    phase: string;
    outcome: string | null;
    started_at: string;
    safe_detail: string | null;
  }[];
};
type Revision = {
  id: string;
  brief: string;
  due_at: string;
  state: string;
  mode: string;
  profile_id: string | null;
  deliveries: Delivery[];
};
function pkt(t: string) {
  return (
    new Date(t).toLocaleString("en-GB", { timeZone: "Asia/Karachi" }) + " PKT"
  );
}
function deliveryLabel(state: string) {
  const labels: Record<string, string> = {
    queued: "Queued",
    uploading: "Preparing media",
    submitting: "Sending",
    submitted: "Waiting for confirmation",
    published: "Published",
    failed: "Failed",
    uncertain: "Publication unconfirmed",
    needs_action: "Action needed",
    retry_wait: "Waiting to retry",
    confirmed_manual: "Confirmed by you",
    cancelled: "Cancelled",
  };
  return labels[state] ?? state.replaceAll("_", " ");
}

function deliveryHelp(d: Delivery, paused: boolean, due: string) {
  if (d.state === "queued") {
    if (paused)
      return "Publishing is paused. Check the scheduled time and review your queue before resuming.";
    if (Date.parse(due) > Date.now())
      return "Scheduled for " + pkt(due) + ". Keep this computer awake.";
    return "Waiting for the local agent. It checks about every 15 seconds. If this stays queued, check the last agent update in Settings.";
  }
  const provider =
    d.identity.provider === "buffer" ? "Buffer" : d.identity.platform;
  if (d.state === "submitted") {
    if (
      [
        "lookup_unsupported",
        "permission_denied",
        "check_publication",
        "missing_keyring_entry",
      ].includes(d.error_code ?? "")
    ) {
      return "Automatic confirmation is unavailable. Check the original account and record the link only if you find the post.";
    }
    return (
      provider +
      " accepted this request. The worker will check again at " +
      pkt(d.next_run_at) +
      ". No action is needed right now."
    );
  }
  if (d.state === "uncertain")
    return "This post may already be live. Check the destination and its queue before doing anything else.";
  if (d.error_code === "safe_rejection") {
    const hints: Record<string, string> = {
      caption_length: "Shorten the caption before approving a new version.",
      media_format:
        "Check the image or video format before approving a new version.",
      post_format:
        "The post format was rejected. Check the destination and post type before trying again.",
      duplicate_content:
        "Check the account for an existing copy before retrying.",
      channel_access: "Check publishing permissions for this account first.",
    };
    const detail = d.attempts.at(-1)?.safe_detail ?? "";
    return (
      provider +
      " rejected this request before creating a post. " +
      (hints[detail] ??
        "Retry sends only to this destination. If it fails again, cancel this delivery and review the draft.")
    );
  }
  if (!d.error_code) return null;
  const errors: Record<string, string> = {
    provider_rejected:
      "The provider reported a failed post. Check its queue for the reason.",
    permission_denied:
      "Check publishing access for this account before approving again.",
    approval_changed:
      "The approved file or destination changed. Review and approve a new version.",
    quota_wait: "The provider's request limit was reached.",
    missed_schedule:
      "Cancel this delivery, then reopen the draft to approve a new time.",
    finish_on_phone: "Finish publishing on your phone, then confirm here.",
    manual_export:
      "Download the caption and media, then publish on the selected account.",
  };
  return errors[d.error_code] ?? d.error_code.replaceAll("_", " ");
}

function summaryLabel(r: Revision) {
  if (r.state !== "partial") return deliveryLabel(r.state);
  const counts = new Map<string, number>();
  for (const d of r.deliveries)
    counts.set(d.state, (counts.get(d.state) ?? 0) + 1);
  return Array.from(
    counts,
    ([state, n]) => n + " " + deliveryLabel(state).toLowerCase(),
  ).join(" · ");
}

export function History({ csrf, paused }: { csrf: string; paused: boolean }) {
  const [rows, setRows] = useState<Revision[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = useCallback(() => {
    void api<Revision[]>("/revisions")
      .then(setRows)
      .catch((e) => setMessage(e.message));
  }, []);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 15000);
    window.addEventListener("queue-update", refresh);
    return () => {
      clearInterval(timer);
      window.removeEventListener("queue-update", refresh);
    };
  }, [refresh]);
  async function change(id: string, action: string, body?: unknown) {
    setBusy(true);
    setMessage("");
    try {
      await api(
        "/deliveries/" + id + "/" + action,
        "POST",
        body ?? (action === "retry" ? { reason: "Owner requested retry" } : {}),
        csrf,
        crypto.randomUUID(),
      );
      refresh();
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <div className="sectionhead">
        <div>
          <h1>Queue & history</h1>
          <p>Open a post to see the result for each account.</p>
        </div>
        <button className="quiet" onClick={refresh}>
          <Icon name="refresh" />
          Refresh history
        </button>
      </div>
      {!rows.length && (
        <div className="empty card">
          <Icon name="history" size={32} />
          <h2>No posts yet</h2>
          <p>Approved posts will appear here.</p>
          <a className="primary" href="#compose">
            Create a post <Icon name="arrow" />
          </a>
        </div>
      )}
      {rows.map((r) => (
        <details className="card campaign" key={r.id}>
          <summary>
            <span>
              <strong>
                {r.brief || r.deliveries[0]?.caption || "Approved draft"}
              </strong>
              <small>{pkt(r.due_at)}</small>
            </span>
            <span className="route">{summaryLabel(r)}</span>
          </summary>
          {r.deliveries.map((d) => (
            <article key={d.id}>
              <h3>
                <Network name={d.identity.platform} />
                {d.identity.platform} · {d.identity.display_name} (
                {d.identity.author_kind})
              </h3>
              <p>
                {d.state === "published" && r.mode === "simulation"
                  ? "Simulated publication"
                  : deliveryLabel(d.state)}{" "}
                · {pkt(d.updated_at)}
              </p>
              <p>{deliveryHelp(d, paused, r.due_at)}</p>
              <p className="caption">{d.caption}</p>
              {d.state === "retry_wait" && (
                <p>Next attempt · {pkt(d.next_run_at)}</p>
              )}

              {d.permalink && (
                <a href={d.permalink} rel="noreferrer">
                  View post on {d.identity.platform} ↗
                </a>
              )}
              <div className="actions">
                {d.can_export && (
                  <button
                    disabled={busy}
                    onClick={() => void change(d.id, "manual")}
                  >
                    Switch to manual export
                  </button>
                )}
                {d.exportable && (
                  <>
                    <a href={"/api/v1/deliveries/" + d.id + "/export"}>
                      Download manual export
                    </a>
                    <button
                      disabled={busy}
                      onClick={() => void change(d.id, "confirm")}
                    >
                      Confirm manual completion
                    </button>
                  </>
                )}
                {d.error_code === "finish_on_phone" && (
                  <button
                    disabled={busy}
                    onClick={() => void change(d.id, "confirm")}
                  >
                    Record phone completion
                  </button>
                )}
                {d.retryable && (
                  <button
                    disabled={busy}
                    onClick={() => void change(d.id, "retry")}
                  >
                    Retry {d.identity.platform} only
                  </button>
                )}
                {d.cancellable && (
                  <button
                    className="quiet"
                    disabled={busy}
                    onClick={() => void change(d.id, "cancel")}
                  >
                    Cancel delivery
                  </button>
                )}
              </div>
              {(d.state === "uncertain" ||
                (d.state === "submitted" &&
                  [
                    "permission_denied",
                    "lookup_unsupported",
                    "check_publication",
                    "missing_keyring_entry",
                  ].includes(d.error_code ?? ""))) && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const data = new FormData(e.currentTarget);
                    void change(d.id, "reconcile", {
                      outcome: "found",
                      permalink: data.get("link"),
                    });
                  }}
                >
                  <h4>Check publication</h4>
                  <p>
                    Only paste a link if you can see this exact post on{" "}
                    {d.identity.platform}. Recording a link marks it as verified
                    by you and never sends a post.
                  </p>
                  <label>
                    Link to the published post
                    <input name="link" type="url" required />
                  </label>
                  <div className="actions">
                    <button disabled={busy}>I found this post</button>
                    {d.state === "uncertain" && !d.remote_id && (
                      <button
                        className="quiet"
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          if (
                            window.confirm(
                              "I checked the account and queue. No post exists. Close this attempt without resending?",
                            )
                          )
                            void change(d.id, "reconcile", {
                              outcome: "absent",
                            });
                        }}
                      >
                        Confirm no post exists
                      </button>
                    )}
                  </div>
                </form>
              )}
              {(d.remote_id || d.attempts.length > 1) && (
                <details className="log">
                  <summary>Delivery details</summary>
                  {d.remote_id && (
                    <small>Provider reference · {d.remote_id}</small>
                  )}
                  {d.attempts.length > 1 && (
                    <ol aria-label="Delivery attempts">
                      {d.attempts.map((a, i) => (
                        <li key={i}>
                          <small>
                            {pkt(a.started_at)} ·{" "}
                            {a.outcome === "submitted"
                              ? "Request accepted"
                              : deliveryLabel(a.outcome ?? a.phase)}
                          </small>
                        </li>
                      ))}
                    </ol>
                  )}
                </details>
              )}
            </article>
          ))}
          {!r.profile_id && r.deliveries.some((d) => d.profile_eligible) && (
            <details className="log">
              <summary>Save a publishing profile</summary>
              <form
                className="profile"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  setBusy(true);
                  try {
                    await api(
                      "/settings/profile",
                      "POST",
                      {
                        revision_id: r.id,
                        account_ids: data.getAll("destination"),
                        verified: true,
                        delay_minutes: Number(data.get("delay")),
                      },
                      csrf,
                    );
                    window.dispatchEvent(new Event("queue-update"));
                    setMessage(
                      "Profile enabled. Open Settings to upload and publish.",
                    );
                  } catch (err) {
                    setMessage((err as Error).message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <p>
                  Choose verified posts with original proportions. Future
                  profile uploads reuse the same media type, destinations and
                  exact captions above. Enabling replaces your previous profile.
                </p>
                {r.deliveries
                  .filter((d) => d.profile_eligible)
                  .map((d) => (
                    <label key={d.id}>
                      <input
                        type="checkbox"
                        name="destination"
                        value={d.account_id}
                      />{" "}
                      {d.identity.platform} · {d.identity.display_name}
                    </label>
                  ))}
                <label>
                  Delay after upload in minutes (0–1440)
                  <input
                    type="number"
                    name="delay"
                    defaultValue="0"
                    min="0"
                    max="1440"
                    required
                  />
                </label>
                <label>
                  <input type="checkbox" required />{" "}
                  {r.mode === "simulation"
                    ? "I checked the simulated result."
                    : "I verified the actual accounts, captions, audience, playback and links."}{" "}
                  I approve reuse without individual preview.
                </label>
                <button disabled={busy}>
                  Enable {r.mode === "simulation" ? "simulated" : "live"}{" "}
                  profile
                </button>
              </form>
            </details>
          )}
        </details>
      ))}
      <p role="status">{message}</p>
    </section>
  );
}
