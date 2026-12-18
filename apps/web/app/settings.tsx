"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "./client";

type Profile = {
  id: string;
  accounts: Record<
    string,
    {
      caption: string;
      identity: { display_name: string; platform: string; author_kind: string };
    }
  >;
  delay_minutes: number;
  mime: string;
};
type Status = {
  profile: Profile | null;
  restore_review: boolean;
  heartbeat: string | null;
  limits: Record<string, { reset: string; remaining: number }> | null;
};
function local(time: string) {
  return (
    new Date(time).toLocaleString("en-GB", { timeZone: "Asia/Karachi" }) +
    " PKT"
  );
}

export function Settings({
  csrf,
  paused,
  dry,
}: {
  csrf: string;
  paused: boolean;
  dry: boolean;
}) {
  const [status, setStatus] = useState<Status | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef<{ key: string; id: string; profile: string } | null>(
    null,
  );
  const refresh = useCallback(() => {
    void api<Status>("/settings/profile")
      .then(setStatus)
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
  const profile = status?.profile;
  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return;
    const form = event.currentTarget;
    const upload = new FormData();
    upload.append("file", new FormData(form).get("asset") as File);
    setBusy(true);
    try {
      if (!pending.current || pending.current.profile !== profile.id) {
        const asset = await api<{ id: string }>(
          "/assets",
          "POST",
          upload,
          csrf,
        );
        pending.current = {
          key: crypto.randomUUID(),
          id: asset.id,
          profile: profile.id,
        };
      }
      await api(
        "/profile/publish",
        "POST",
        {
          profile_id: profile.id,
          asset_id: pending.current.id,
          rights_and_content_checked: true,
        },
        csrf,
        pending.current.key,
      );
      pending.current = null;
      form.reset();
      setMessage(
        dry ? "Simulation queued." : "Live delivery queued. Check history.",
      );
      window.dispatchEvent(new Event("queue-update"));
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function disable() {
    setBusy(true);
    try {
      await api("/settings/profile", "DELETE", undefined, csrf);
      setMessage("Profile disabled. Existing approvals remain in history.");
      refresh();
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section id="settings">
      <div className="sectionhead">
        <div>
          <h1>Settings</h1>
          <p>Check the local agent and manage publishing preferences.</p>
        </div>
      </div>
      <div className="grid">
        <article className="card">
          <h2>Local agent</h2>
          <p>
            Last check ·{" "}
            {status?.heartbeat
              ? local(status.heartbeat)
              : "Waiting for the agent"}
          </p>
          {status?.restore_review && (
            <p role="alert">
              Restored paused. Check unresolved posts in history before
              resuming.
            </p>
          )}
          <p>
            Media and delivery records stay on this computer until you remove
            them. Pause publishing before backing up.
          </p>
          {status?.limits && (
            <details className="options">
              <summary>Buffer requests remaining</summary>
              <p>
                These count API requests, including status checks. One post can
                use several requests.
              </p>
              {Object.entries(status.limits).map(([window, limit]) => (
                <p key={window}>
                  {window} · {limit.remaining} remaining · resets{" "}
                  {local(limit.reset)}
                </p>
              ))}
            </details>
          )}
        </article>
        <article className="card">
          <h3>
            {profile ? "Publishing profile enabled" : "Individual approval"}
          </h3>
          {!profile ? (
            <p>
              To enable Upload and publish, open a successful photo or video
              post in the <a href="#history">queue</a> and choose Save a
              publishing profile. Ordinary uploads always create drafts.
            </p>
          ) : (
            <form key={profile.id} onSubmit={publish}>
              <p>
                {profile.mime === "image/jpeg" ? "Photo" : "Video"} · Original
                proportions ·{" "}
                {profile.delay_minutes
                  ? profile.delay_minutes + " min after upload"
                  : "Publish now"}
              </p>
              {Object.entries(profile.accounts).map(([id, target]) => (
                <div key={id}>
                  <b>
                    {target.identity.platform} · {target.identity.display_name}{" "}
                    ({target.identity.author_kind})
                  </b>
                  <p className="caption">{target.caption}</p>
                </div>
              ))}
              <fieldset disabled={busy || paused}>
                <label>
                  Profile media
                  <input
                    type="file"
                    required
                    name="asset"
                    accept={
                      profile.mime === "image/jpeg"
                        ? "image/png,image/jpeg"
                        : "video/mp4"
                    }
                    onChange={() => {
                      pending.current = null;
                    }}
                  />
                </label>
                <label>
                  <input type="checkbox" required /> I checked this content,
                  rights and disclosures for the saved captions.
                </label>
                <button>
                  Upload and publish{dry ? " · simulation" : " · live"}
                </button>
              </fieldset>
              {paused && <p>Resume publishing to use this profile.</p>}
              <button
                type="button"
                className="quiet"
                onClick={disable}
                disabled={busy}
              >
                Disable profile
              </button>
            </form>
          )}
        </article>
      </div>
      <p role="status">{message}</p>
    </section>
  );
}
