"use client";

import { FormEvent, useCallback, useEffect, useState, useRef } from "react";
import { Account, api } from "./client";

import { Logo } from "./network";

type Destination = {
  id: string;
  name: string;
  platform: string;
  kind: string;
  route: string;
  reason: string;
  service_id: string;
};
type Review = { channels: Destination[]; review: string };
type Connection = {
  connected: boolean;
  paused: boolean;
  heartbeat: string | null;
  profile: boolean;
  org?: string;
  orgs?: { id: string; name: string }[];
  generation?: string;
  channels?: string[];
};
type Props = {
  csrf: string;
  accounts: Account[];
  setAccounts: (items: Account[]) => void;
  paused: boolean;
  setPaused: (value: boolean) => void;
};

const channelHelp =
  "https://support.buffer.com/articles/connecting-your-channels-to-buffer-HvWLgAJvL9";
const keys = "https://publish.buffer.com/settings/api";
const networks = ["Facebook", "Instagram", "LinkedIn", "TikTok"];
function Route({ route }: { route: string }) {
  return (
    <span className={"route " + route}>
      {{
        automatic: "Automatic",
        reminder: "Phone reminder",
        manual: "Manual export",
        blocked: "Unavailable",
      }[route] || route}
    </span>
  );
}

export default function Connections({
  csrf,
  accounts,
  setAccounts,
  paused,
  setPaused,
}: Props) {
  const [info, setInfo] = useState<Connection | null>(null);
  const [org, setOrg] = useState("");
  const [review, setReview] = useState<Review | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [confirm, setConfirm] = useState<"disconnect" | "enable" | null>(null);
  const saved = !!info?.channels?.length;
  const choosing = !!info?.connected && (!saved || !!review);
  const step = !info?.connected ? 1 : choosing ? 2 : 3;
  const active = accounts.filter((a) => a.capabilities.route === "automatic");
  const sendable = accounts.some((a) =>
    ["automatic", "reminder"].includes(a.capabilities.route),
  );
  const needsConsent = review?.channels.some(
    (c) => selected.includes(c.id) && c.route !== "manual",
  );
  const currentOrg = info?.orgs?.find((o) => o.id === info.org);
  const generation = useRef<string | undefined>(undefined);
  const update = useCallback(
    (data: Connection) => {
      generation.current = data.generation;
      setInfo(data);
      setPaused(data.paused);
      setOrg(data.org || (data.orgs?.length === 1 ? data.orgs[0].id : ""));
      setReview(null);
      setConsent(false);
      setConfirm(null);
      window.dispatchEvent(new Event("queue-update"));
    },
    [setPaused],
  );
  useEffect(() => {
    let current = true;
    void api<Connection>("/connections")
      .then((r) => {
        if (current) update(r);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    const timer = setInterval(() => {
      const before = generation.current;
      void api<Connection>("/connections")
        .then(async (r) => {
          if (!current || before !== generation.current) return;
          setPaused(r.paused);
          if (r.generation !== before) {
            update(r);
            setAccounts(await api<Account[]>("/accounts"));
            setMessage(
              "Pages changed in another window. Review the current selection.",
            );
          } else setInfo(r);
        })
        .catch((e) => setError(e.message));
    }, 15000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [update, setPaused, setAccounts]);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function connect(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const key = new FormData(form).get("key");
    form.reset();
    void run(async () => {
      const result = await api<Connection>(
        "/connections/buffer",
        "POST",
        { key },
        csrf,
      );
      update(result);
      setMessage("Buffer key verified. Choose an organization to find pages.");
    });
  }
  function find() {
    void run(async () => {
      const result = await api<Review>(
        "/connections/discover",
        "POST",
        { org, generation: info?.generation },
        csrf,
      );
      setReview(result);
      setConsent(false);
      setSelected(
        result.channels
          .filter(
            (c) => c.route !== "blocked" && info?.channels?.includes(c.id),
          )
          .map((c) => c.id),
      );
    });
  }
  function select() {
    void run(async () => {
      const result = await api<Connection>(
        "/connections/select",
        "POST",
        {
          org,
          review: review?.review,
          generation: info?.generation,
          channels: selected,
          consent,
        },
        csrf,
      );
      update(result);
      setAccounts(await api<Account[]>("/accounts"));
      setMessage("Pages saved. Publishing is paused until you enable it.");
    });
  }
  function toggle(value: boolean) {
    void run(async () => {
      const state = await api<{ paused: boolean }>(
        "/settings/pause",
        "POST",
        { paused: value, generation: info?.generation },
        csrf,
      );
      setPaused(state.paused);
      setConfirm(null);
      setMessage(
        state.paused
          ? "Future sends paused. Requests already sent cannot be recalled."
          : "Publishing enabled for approved deliveries. Check the queue for results.",
      );
    });
  }
  function disconnect() {
    void run(async () => {
      update(
        await api<Connection>(
          "/connections/buffer?generation=" +
            encodeURIComponent(info?.generation ?? ""),
          "DELETE",
          undefined,
          csrf,
        ),
      );
      setAccounts([]);
      setSelected([]);
      setMessage(
        "Local key removed. Revoke the key in Buffer settings to end provider access.",
      );
    });
  }
  function refresh() {
    void run(async () => {
      setAccounts(
        await api<Account[]>(
          "/accounts/refresh",
          "POST",
          { account_ids: accounts.map((a) => a.id) },
          csrf,
        ),
      );
      setMessage(
        "Permissions refreshed. Review any unavailable pages before publishing.",
      );
    });
  }
  return (
    <section id="connections" className="connections">
      <div className="pageTitle">
        <h1>{saved ? "Connected pages" : "Connect your pages"}</h1>
        <p>Choose which accounts can receive your approved posts.</p>
      </div>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {!info && !error && <p role="status">Checking local connections…</p>}
      {info && (
        <>
          {step < 3 && (
            <ol className="progressSteps">
              {["Connect Buffer", "Choose pages", "Publishing"].map(
                (name, i) => (
                  <li
                    key={name}
                    aria-current={step === i + 1 ? "step" : undefined}
                    className={step >= i + 1 ? "reached" : ""}
                  >
                    <span>{step > i + 1 ? "✓" : i + 1}</span>
                    {name}
                  </li>
                ),
              )}
            </ol>
          )}
          <div className="connectionGrid">
            <div className="connectionPanel">
              <div className="bufferHeading">
                <Logo network="Buffer" />
                <div>
                  <h2>Buffer</h2>
                  <small>{currentOrg?.name || "Personal API key"}</small>
                </div>
                {info.connected && (
                  <span className="verified">✓ Key saved</span>
                )}
              </div>
              {!info.connected ? (
                <form onSubmit={connect}>
                  <fieldset disabled={busy}>
                    <h3>Authorize your social accounts</h3>
                    <p>
                      In Buffer, choose <b>+ New → Connect a New Channel</b>.
                      Sign in with each network and approve the pages you
                      manage.
                    </p>
                    <div className="actions">
                      <a
                        className="outlineLink"
                        href="https://publish.buffer.com/"
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open Buffer ↗
                      </a>
                      <a href={channelHelp} target="_blank" rel="noreferrer">
                        Connection guide ↗
                      </a>
                    </div>
                    <hr />
                    <h3>Link this computer</h3>
                    <p>
                      Create a key in{" "}
                      <a href={keys} target="_blank" rel="noreferrer">
                        Buffer settings → API ↗
                      </a>
                      . Give it account read access, plus read and write access
                      to posts and assets.
                    </p>
                    <label>
                      Buffer API key
                      <input
                        name="key"
                        type="password"
                        autoComplete="off"
                        required
                        maxLength={4096}
                        placeholder="Paste your private API key"
                      />
                    </label>
                    <small>
                      The key is saved in your operating system’s keyring. Never
                      enter a social password here. Use a free account without
                      prepaid credits.
                    </small>
                    <button className="connectAction">
                      {busy ? "Checking key…" : "Verify and connect"}
                    </button>
                  </fieldset>
                </form>
              ) : (
                <>
                  {choosing && (
                    <fieldset disabled={busy}>
                      <h3>Choose your organization</h3>
                      <div className="orgPicker">
                        <select
                          aria-label="Buffer organization"
                          value={org}
                          disabled={!!info.org}
                          onChange={(e) => {
                            setOrg(e.target.value);
                            setReview(null);
                            setConsent(false);
                          }}
                        >
                          <option value="">Select organization</option>
                          {info.orgs?.map((o) => (
                            <option key={o.id} value={o.id}>
                              {o.name}
                            </option>
                          ))}
                        </select>
                        <button disabled={!org} onClick={find}>
                          {busy ? "Checking…" : "Find pages"}
                        </button>
                      </div>
                      <small>
                        The first selection binds this desk to one organization
                        to protect delivery history.
                      </small>
                      {review && (
                        <>
                          <hr />
                          <h3>Pages · {selected.length} of 3 selected</h3>
                          {!review.channels.length && (
                            <p>
                              No supported channels found.{" "}
                              <a
                                href="https://publish.buffer.com/"
                                target="_blank"
                                rel="noreferrer"
                              >
                                Add a page in Buffer ↗
                              </a>
                              , then try Find pages again.
                            </p>
                          )}
                          {review.channels.map((c) => (
                            <label className="channelRow" key={c.id}>
                              <input
                                type="checkbox"
                                disabled={
                                  c.route === "blocked" ||
                                  (!selected.includes(c.id) &&
                                    selected.length >= 3)
                                }
                                checked={selected.includes(c.id)}
                                onChange={(e) => {
                                  setSelected(
                                    e.target.checked
                                      ? [...selected, c.id]
                                      : selected.filter((id) => id !== c.id),
                                  );
                                  setConsent(false);
                                }}
                              />
                              <Logo network={c.platform} />
                              <span>
                                <b>{c.name}</b>
                                <small>
                                  {c.platform} · {c.kind} · {c.service_id}
                                </small>
                                {c.reason && <small>{c.reason}</small>}
                              </span>
                              <Route route={c.route} />
                            </label>
                          ))}
                          {needsConsent && (
                            <label className="grant">
                              <input
                                type="checkbox"
                                checked={consent}
                                onChange={(e) => setConsent(e.target.checked)}
                              />{" "}
                              Allow automatic publishing or phone reminders for
                              approved posts on the selected pages, as shown
                              above.
                            </label>
                          )}
                          <div className="actions">
                            <button
                              disabled={
                                !selected.length ||
                                (!!needsConsent && !consent) ||
                                !paused
                              }
                              onClick={select}
                            >
                              Save pages
                            </button>
                            {saved && (
                              <button
                                className="quiet"
                                onClick={() => {
                                  setReview(null);
                                  setConsent(false);
                                }}
                              >
                                Cancel
                              </button>
                            )}
                          </div>
                        </>
                      )}
                    </fieldset>
                  )}
                  {saved && !choosing && (
                    <>
                      {accounts.map((a) => (
                        <div className="channelRow" key={a.id}>
                          <Logo network={a.platform} />
                          <span>
                            <b>{a.display_name}</b>
                            <small>
                              {a.platform} · {a.author_kind}
                            </small>
                            {a.capabilities.reason && (
                              <small>{a.capabilities.reason}</small>
                            )}
                          </span>
                          <Route route={a.capabilities.route} />
                        </div>
                      ))}
                      <div className="actions">
                        <button
                          className="quiet"
                          disabled={busy || !paused}
                          onClick={find}
                        >
                          Change pages
                        </button>
                        <button
                          className="quiet"
                          disabled={busy}
                          onClick={refresh}
                        >
                          Check access
                        </button>
                      </div>
                    </>
                  )}
                  {!paused && (
                    <small>
                      Pause publishing to change or disconnect pages.
                    </small>
                  )}
                  <hr />
                  {confirm === "disconnect" ? (
                    <div>
                      <h3>Remove access from this computer?</h3>
                      <p>
                        This clears the saved key and profile. Unsent posts will
                        need review. Revoke the key in{" "}
                        <a href={keys} target="_blank" rel="noreferrer">
                          Buffer settings ↗
                        </a>{" "}
                        too.
                      </p>
                      <div className="actions">
                        <button disabled={busy} onClick={disconnect}>
                          Remove saved key
                        </button>
                        <button
                          className="quiet"
                          onClick={() => setConfirm(null)}
                        >
                          Keep connection
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      disabled={busy || !paused}
                      className="textAction"
                      onClick={() => setConfirm("disconnect")}
                    >
                      Disconnect Buffer
                    </button>
                  )}
                </>
              )}
            </div>
            <aside>
              {!saved || choosing ? (
                <div className="connectionPanel">
                  <h3>Supported destinations</h3>
                  <p>Choose up to three channels on Buffer Free.</p>
                  {networks.map((n, i) => (
                    <div key={n} className="platformRow">
                      <Logo network={n} />
                      <span>
                        <b>{n}</b>
                        <small>
                          {
                            [
                              "Facebook Page",
                              "Professional account",
                              "Personal profile or company Page",
                              "Manual export",
                            ][i]
                          }
                        </small>
                      </span>
                    </div>
                  ))}
                  <small>
                    Availability depends on the account and post format. TikTok
                    audience and disclosure settings must be completed in the
                    app.
                  </small>
                </div>
              ) : (
                <div className="connectionPanel">
                  <h3>Automatic publishing</h3>
                  <p>
                    {active.length} eligible{" "}
                    {active.length === 1 ? "page" : "pages"}. The agent sends
                    approved posts at their scheduled time. Reminders still need
                    you to finish on your phone.
                  </p>
                  <a className="outlineLink primary" href="#compose">
                    Create a post →
                  </a>
                  <hr />
                  {confirm === "enable" && paused ? (
                    <>
                      <p>
                        <b>Enable real delivery?</b> Due posts in the{" "}
                        <a href="#history">queue</a> can be sent immediately.
                        Review their captions, audience and destinations first.
                      </p>
                      <div className="actions">
                        <button disabled={busy} onClick={() => toggle(false)}>
                          Enable live dispatch
                        </button>
                        <button
                          className="quiet"
                          onClick={() => setConfirm(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </>
                  ) : (
                    <button
                      className="quiet"
                      disabled={busy || (paused && !sendable)}
                      onClick={() =>
                        paused ? setConfirm("enable") : toggle(true)
                      }
                    >
                      {paused ? "Enable publishing" : "Pause publishing"}
                    </button>
                  )}
                  <small className="lastSeen">
                    {info.heartbeat
                      ? "Agent last active at " +
                        new Date(info.heartbeat).toLocaleTimeString("en-GB", {
                          timeZone: "Asia/Karachi",
                        }) +
                        " PKT"
                      : "Waiting for the agent"}
                  </small>
                </div>
              )}
              <div className="tipPanel">
                <h3>
                  {info.profile
                    ? "Publishing profile enabled"
                    : "You control every send"}
                </h3>
                <p>
                  {info.profile ? (
                    <a href="#settings">
                      Review saved captions or disable the profile →
                    </a>
                  ) : saved ? (
                    <>
                      After a successful live test, verify the post in{" "}
                      <a href="#history">Queue and history</a> to enable a
                      reusable publishing profile. Ordinary uploads stay drafts.
                    </>
                  ) : (
                    "Connecting a page won’t publish anything. Review the post and choose Publish now or schedule it for later."
                  )}
                </p>
              </div>
            </aside>
          </div>
        </>
      )}
    </section>
  );
}
