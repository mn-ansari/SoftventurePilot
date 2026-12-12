"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { Account, api } from "./client";

export default function Desk() {
  const [csrf, setCsrf] = useState("");
  const [password, setPassword] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [paused, setPaused] = useState(true);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const restore = useCallback(async () => {
    const session = await api<{csrf:string; paused:boolean}>("/session");
    setAccounts(await api<Account[]>("/accounts"));
    setPaused(session.paused);
    setCsrf(session.csrf);
  }, []);
  useEffect(() => { void Promise.resolve().then(restore).catch(() => {}); }, [restore]);
  async function act(task: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try { await task(); } catch (err) { setMessage((err as Error).message); } finally { setBusy(false); }
  }
  function login(event: FormEvent) {
    event.preventDefault();
    void act(async () => { await api("/session/login","POST",{password}); setPassword(""); await restore(); });
  }
  return <><header><strong>SoftVentures</strong><span className="badge">● Dry run</span>
    {csrf && <button className="quiet" disabled={busy} onClick={() => void act(async () => {
      await api("/session/logout","POST",{},csrf); setCsrf(""); })}>Sign out</button>}</header>
    <main><h1>Publishing desk</h1>
    {!csrf ? <form className="card login" onSubmit={login}><h2>Owner sign-in</h2>
      <label>Local password<input type="password" required autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} /></label>
      <button disabled={busy}>Sign in</button></form> : <>
      <section className="bar"><div><h2>Dispatch {paused ? "paused" : "enabled"}</h2><small>Local simulation · Pakistan time</small></div>
      <button disabled={busy} onClick={()=>void act(async()=>{ const r=await api<{paused:boolean}>("/settings/pause","POST",{paused:!paused},csrf); setPaused(r.paused); })}>{paused ? "Resume" : "Pause"} dispatch</button></section>
      <section><div className="sectionhead"><h2>Destinations</h2><button className="quiet" disabled={busy} onClick={()=>void act(async()=>{
        setAccounts(await api<Account[]>("/accounts/refresh","POST",{account_ids:accounts.map(a=>a.id)},csrf)); setMessage("Simulated permissions refreshed.");
      })}>Refresh permissions</button></div>
      <div className="grid">{accounts.map(a=><article className="card" key={a.id}>
        <small>{a.platform} · {a.author_kind}</small><h3>{a.display_name}</h3><b>{a.capabilities.route === "manual" ? "Manual export" : "Automatic simulation"}</b>
        <p>{a.capabilities.reason}</p><small>Checked {new Date(a.checked_at).toLocaleString("en-GB",{timeZone:"Asia/Karachi"})} PKT</small>
      </article>)}</div></section>
    </>}<p role="status">{message}</p></main></>;
}
