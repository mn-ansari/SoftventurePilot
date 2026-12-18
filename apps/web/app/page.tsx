"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { Account, api } from "./client";
import Composer from "./composer";
import { History } from "./delivery";
import { Settings } from "./settings";
import Connections from "./connections";
import { Network } from "./network";

import { Core, Icon, Signal } from "./visual";

const tabs = {
  compose: "Compose",
  history: "Queue",
  connections: "Accounts",
  settings: "Settings",
} as const;
type Tab = keyof typeof tabs;
function currentTab(fallback: Tab): Tab {
  const hash = window.location.hash.slice(1);
  if (hash === "destinations") return "connections";
  return Object.hasOwn(tabs, hash) ? (hash as Tab) : fallback;
}
export default function Desk() {
  const [managed, setManaged] = useState(false);
  const [tab, setTab] = useState<Tab>("compose");
  const [visible, setVisible] = useState(false);
  const [loading, setLoading] = useState(true);
  const [csrf, setCsrf] = useState("");
  const [password, setPassword] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [paused, setPaused] = useState(true);
  const [dry, setDry] = useState(true);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const restore = useCallback(async () => {
    const session = await api<{
      csrf: string;
      paused: boolean;
      dry_run: boolean;
      connected_desk: boolean;
    }>("/session");
    setDry(session.dry_run);
    setManaged(session.connected_desk);
    const targets = await api<Account[]>("/accounts");
    setAccounts(targets);
    setTab(
      currentTab(
        session.connected_desk && !targets.length ? "connections" : "compose",
      ),
    );
    setPaused(session.paused);
    setCsrf(session.csrf);
  }, []);

  useEffect(() => {
    void Promise.resolve()
      .then(restore)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [restore]);
  useEffect(() => {
    function navigate() {
      setTab(
        currentTab(managed && !accounts.length ? "connections" : "compose"),
      );
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, [managed, accounts.length]);
  const targets = accounts.filter((a) => a.capabilities.route !== "blocked");
  async function act(task: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await task();
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function login(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      await api("/session/login", "POST", { password });
      setPassword("");
      setVisible(false);
      await restore();
    });
  }

  const onAccounts = tab === "connections";
  const status = dry
    ? "Dry run"
    : paused
      ? "Publishing paused"
      : "Publishing on";
  return (
    <>
      <header>
        <div className="mast">
          <strong className="brand">
            <span aria-hidden="true" className="mark" />
            Soft<span>Ventures</span>
          </strong>
          {csrf ? (
            <>
              <nav aria-label="Workspace">
                {(Object.keys(tabs) as Tab[]).map((id) => (
                  <a
                    key={id}
                    href={"#" + id}
                    aria-current={tab === id ? "page" : undefined}
                  >
                    <Icon name={id} />
                    {tabs[id]}
                  </a>
                ))}
              </nav>
              <div className="tools">
                <span className="badge">
                  <i />
                  {status}
                  {dry && (paused ? " · Paused" : " · Running")}
                </span>
                <button
                  className="iconButton"
                  title="Sign out"
                  aria-label="Sign out"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      await api("/session/logout", "POST", {}, csrf);
                      setCsrf("");
                      setAccounts([]);
                      history.replaceState(null, "", location.pathname);
                    })
                  }
                >
                  <Icon name="exit" size={20} />
                </button>
              </div>
            </>
          ) : (
            <span className="local">
              <Icon name="lock" size={15} /> Local workspace
            </span>
          )}
        </div>
      </header>
      {loading ? (
        <main className="loading" role="status">
          Opening workspace…
        </main>
      ) : !csrf ? (
        <main className="gate">
          <Core />
          <form className="login" onSubmit={login}>
            <span className="eyebrow">
              <Icon name="pulse" />
              Publishing agent
            </span>
            <h1>Welcome back</h1>
            <p>Sign in to manage your social posts.</p>
            <label htmlFor="password">Local password</label>
            <div className="password">
              <Icon name="lock" />
              <input
                id="password"
                type={visible ? "text" : "password"}
                placeholder="Enter your password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button
                className="iconButton"
                aria-label={visible ? "Hide password" : "Show password"}
                type="button"
                onClick={() => setVisible(!visible)}
              >
                <Icon name={visible ? "hide" : "eye"} />
              </button>
            </div>
            <p role="alert">{message}</p>
            <button className="signIn" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
              <Icon name="arrow" />
            </button>
            <small>Use the password you set on this computer.</small>
          </form>
        </main>
      ) : (
        <main className="workspace">
          <div className="agent">
            <Signal />
            <span className="eyebrow">
              <Icon name="pulse" size={21} />
              Publishing agent
            </span>
            {!(managed && onAccounts) && (
              <button
                className="quiet"
                disabled={busy}
                onClick={() =>
                  void act(async () => {
                    if (managed && paused) {
                      window.location.hash = "connections";
                      return;
                    }
                    const r = await api<{ paused: boolean }>(
                      "/settings/pause",
                      "POST",
                      { paused: !paused },
                      csrf,
                    );
                    setPaused(r.paused);
                  })
                }
              >
                <Icon
                  name={paused ? (managed ? "settings" : "play") : "pause"}
                  size={15}
                />
                {managed
                  ? paused
                    ? "Manage publishing"
                    : "Pause publishing"
                  : paused
                    ? "Resume dispatch"
                    : "Pause dispatch"}
              </button>
            )}
          </div>
          <p role="status">{message}</p>
          <div hidden={tab !== "compose"}>
            {targets.length ? (
              <Composer
                key={targets
                  .map((a) => a.id)
                  .sort()
                  .join(",")}
                csrf={csrf}
                accounts={targets}
                dry={dry}
                paused={paused}
              />
            ) : (
              <div className="card empty">
                <Icon name="connections" size={32} />
                <h1>Connect an account first</h1>
                <p>Choose a page to start preparing posts.</p>
                <a className="primary" href="#connections">
                  Go to accounts <Icon name="arrow" />
                </a>
              </div>
            )}
          </div>
          <div hidden={tab !== "history"}>
            <History paused={paused} csrf={csrf} />
          </div>
          {managed ? (
            <div hidden={!onAccounts}>
              <Connections
                csrf={csrf}
                accounts={accounts}
                setAccounts={setAccounts}
                setPaused={setPaused}
                paused={paused}
              />
            </div>
          ) : (
            <div hidden={!onAccounts}>
              <section>
                <div className="sectionhead">
                  <h1>Accounts</h1>
                  <button
                    className="quiet"
                    disabled={busy}
                    onClick={() =>
                      void act(async () => {
                        setAccounts(
                          await api<Account[]>(
                            "/accounts/refresh",
                            "POST",
                            { account_ids: accounts.map((a) => a.id) },
                            csrf,
                          ),
                        );
                        setMessage("Destination permissions refreshed.");
                      })
                    }
                  >
                    Refresh permissions
                  </button>
                </div>
                {dry && (
                  <p>
                    This workspace only simulates posts.{" "}
                    <a
                      href="http://127.0.0.1:8002/#connections"
                      target="_blank"
                      rel="noreferrer"
                    >
                      Connect real pages ↗
                    </a>
                  </p>
                )}
                <div className="grid">
                  {accounts.map((a) => (
                    <article className="card" key={a.id}>
                      <small>
                        <Network name={a.platform} /> {a.platform} ·{" "}
                        {a.author_kind}
                      </small>
                      <h3>{a.display_name}</h3>
                      <b>
                        {a.capabilities.route === "manual"
                          ? "Manual export"
                          : a.capabilities.route}
                      </b>
                      <p>{a.capabilities.reason}</p>
                      <small>
                        Checked{" "}
                        {new Date(a.checked_at).toLocaleString("en-GB", {
                          timeZone: "Asia/Karachi",
                        })}{" "}
                        PKT
                      </small>
                    </article>
                  ))}
                </div>
              </section>
            </div>
          )}
          <div hidden={tab !== "settings"}>
            <Settings csrf={csrf} paused={paused} dry={dry} />
          </div>
        </main>
      )}
    </>
  );
}
