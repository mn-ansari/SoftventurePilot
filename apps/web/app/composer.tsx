"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { Account, api } from "./client";
import { Icon } from "./visual";
import { Approval } from "./delivery";
import { Network } from "./network";

type Choices = {
  privacy: string;
  comments: boolean;
  duet: boolean;
  stitch: boolean;
  commercial: boolean;
};
export type Preview = {
  account_id: string;
  name: string;
  platform: string;
  author_kind: string;
  caption: string;
  remaining: number;
  route: string;
  reason: string;
  blockers: string[];
  choices: Choices | null;
};
export type Draft = {
  id: string;
  brief: string;
  language: string;
  version: number;
  media: null | { id: string; mime: string; width: number; height: number };
  previews: Preview[];
  upscaled: boolean;
  caption_source: string;
};
type Props = {
  csrf: string;
  accounts: Account[];
  dry: boolean;
  paused: boolean;
};
export default function Composer({ csrf, accounts, dry, paused }: Props) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [list, setList] = useState<{ id: string; brief: string }[]>([]);
  const [selected, setSelected] = useState<string[]>(accounts.map((a) => a.id));
  const [review, setReview] = useState(false);
  const source = useRef<HTMLFormElement>(null);
  const [canReturn, setCanReturn] = useState(false);
  const [filename, setFilename] = useState("");
  const [dirty, setDirty] = useState(false);
  const [active, setActive] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    void api<{ id: string; brief: string }[]>("/drafts")
      .then(setList)
      .catch((e) => setMessage(e.message));
  }, []);
  const preview =
    draft?.previews.find((p) => p.account_id === active) ?? draft?.previews[0];
  async function act(task: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await task();
      setDirty(false);
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    void act(async () => {
      let asset_id = null;
      const file = form.get("file") as File;
      if (file?.size) {
        const upload = new FormData();
        upload.append("file", file);
        asset_id = (await api<{ id: string }>("/assets", "POST", upload, csrf))
          .id;
      }
      const saved = await api<Draft>(
        "/drafts",
        "POST",
        {
          account_ids: selected.filter((id) =>
            accounts.some((a) => a.id === id),
          ),
          asset_id,
          brief: form.get("brief"),
          caption: form.get("caption"),
          language: form.get("language"),
          variant: form.get("variant"),
          link: form.get("link") || null,
        },
        csrf,
      );
      setDraft(saved);
      setCanReturn(true);
      window.scrollTo(0, 0);
      setList((prev) => [saved, ...prev]);
      setActive(selected[0]);
      setDraft(
        await api<Draft>(
          "/drafts/" + saved.id + "/prepare",
          "POST",
          {
            version: saved.version,
            account_ids: saved.previews.map((p) => p.account_id),
          },
          csrf,
        ),
      );
    });
  }
  function edit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!draft || !preview) return;
    const data = new FormData(e.currentTarget);
    const choices =
      preview.platform === "TikTok" && preview.route === "automatic"
        ? {
            [preview.account_id]: {
              privacy: data.get("privacy"),
              comments: data.has("comments"),
              duet: data.has("duet"),
              stitch: data.has("stitch"),
              commercial: data.has("commercial"),
            },
          }
        : {};
    void act(async () => {
      setDraft(
        await api<Draft>(
          "/drafts/" + draft.id,
          "PATCH",
          {
            version: draft.version,
            captions: { [preview.account_id]: data.get("text") },
            choices,
          },
          csrf,
        ),
      );
      setMessage("Preview saved.");
    });
  }

  function openDraft(id: string) {
    if (dirty && !window.confirm("Discard unsaved caption changes?")) return;
    if (!draft && source.current) {
      const input = new FormData(source.current);
      if (
        (filename ||
          input.get("brief") ||
          input.get("caption") ||
          input.get("link")) &&
        !window.confirm("Replace your current content with a saved draft?")
      )
        return;
    }
    void act(async () => {
      const next = id ? await api<Draft>("/drafts/" + id) : null;
      source.current?.reset();
      setCanReturn(false);
      setSelected(accounts.map((a) => a.id));
      setDraft(next);
      setReview(false);
      setActive("");
      setFilename("");
      window.scrollTo(0, 0);
    });
  }
  const step = !draft ? 1 : review ? 3 : 2;
  return (
    <section>
      <div className="sectionhead">
        <div>
          <h1>
            {!draft
              ? "Create a post"
              : review
                ? "Review & schedule"
                : "Preview your post"}
          </h1>
          <p>
            {!draft
              ? "Add your content and choose where to share it."
              : review
                ? "Confirm your captions and choose a time in Pakistan."
                : "Check the caption and media for each account."}
          </p>
        </div>
        <div className="actions">
          {list.length > 0 && (
            <select
              className="draftPicker"
              aria-label="Open saved draft"
              disabled={busy}
              value={draft?.id ?? ""}
              onChange={(e) => openDraft(e.target.value)}
            >
              <option value="">
                {draft ? "New draft" : "Saved drafts (" + list.length + ")"}
              </option>
              {list.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.brief.slice(0, 55) || d.id.slice(0, 8)}
                </option>
              ))}
            </select>
          )}
          {draft && (
            <button
              className="quiet"
              disabled={busy}
              onClick={() => openDraft("")}
            >
              <Icon name="plus" />
              New post
            </button>
          )}
        </div>
      </div>
      <ol className="progressSteps">
        {["Compose", "Preview", "Approve"].map((s, i) => (
          <li
            key={s}
            className={step > i ? "reached" : ""}
            aria-current={step === i + 1 ? "step" : undefined}
          >
            <span>
              {step > i + 1 ? <Icon name="check" size={14} /> : i + 1}
            </span>
            {s}
          </li>
        ))}
      </ol>
      <form ref={source} onSubmit={create} hidden={!!draft}>
        <fieldset disabled={busy} className="compose">
          <div className="card content">
            <h2>
              <Icon name="compose" size={20} /> Post content
            </h2>
            <label className="upload">
              <input
                type="file"
                name="file"
                aria-label="Photo or video"
                accept="image/jpeg,image/png,video/mp4"
                onChange={(e) => setFilename(e.target.files?.[0]?.name ?? "")}
              />
              <Icon name={filename ? "check" : "photo"} size={27} />
              <b>{filename || "Drop a photo or video here"}</b>
              <small>
                {filename ? (
                  "Choose another file"
                ) : (
                  <>
                    or <u>browse files</u> · JPG, PNG, MP4
                  </>
                )}
              </small>
            </label>
            <label>
              What’s your post about?
              <textarea
                aria-label="Brief"
                name="brief"
                rows={4}
                maxLength={8000}
                placeholder="Describe your idea or paste your post text…"
              />
            </label>
            <details className="options">
              <summary>
                <Icon name="settings" />
                Caption, language & format
              </summary>
              <label>
                Use my own caption
                <textarea
                  name="caption"
                  rows={2}
                  maxLength={8000}
                  placeholder="Use this exact text instead of a suggested caption"
                />
              </label>
              <label>
                Contact link
                <input name="link" type="url" placeholder="https://" />
              </label>
              <div className="grid">
                <label>
                  Language
                  <select name="language">
                    <option value="en">English</option>
                    <option value="ur-Latn">Roman Urdu</option>
                  </select>
                </label>
                <label>
                  Preview format
                  <select name="variant">
                    <option value="original">Original proportions</option>
                    <option value="square">Square · 1080 × 1080</option>
                    <option value="portrait">Portrait · 1080 × 1350</option>
                    <option value="vertical">Vertical · 1080 × 1920</option>
                  </select>
                </label>
              </div>
            </details>
          </div>
          <div className="card targets">
            <h2>
              <Icon name="connections" size={21} /> Post to{" "}
              <small>{selected.length} selected</small>
            </h2>
            {accounts.map((a) => (
              <label className="target" key={a.id}>
                <Network name={a.platform} />
                <span>
                  <b>{a.platform}</b>
                  <small>
                    {a.display_name}
                    {a.platform === "LinkedIn" ? " · " + a.author_kind : ""}
                  </small>
                  {a.capabilities.route !== "automatic" && (
                    <small>
                      {a.capabilities.route === "manual"
                        ? "Manual export"
                        : "Phone reminder"}
                    </small>
                  )}
                </span>
                <input
                  type="checkbox"
                  checked={selected.includes(a.id)}
                  onChange={(e) =>
                    setSelected(
                      e.target.checked
                        ? [...selected, a.id]
                        : selected.filter((id) => id !== a.id),
                    )
                  }
                />
              </label>
            ))}
            <button disabled={!selected.length}>
              <Icon name="spark" /> {busy ? "Preparing…" : "Prepare draft"}
              <Icon name="arrow" />
            </button>
            <small>
              {!selected.length
                ? "Select at least one account."
                : "You’ll review the draft before approval."}
            </small>
          </div>
        </fieldset>
      </form>
      {draft &&
        (preview && !review ? (
          <div className="card">
            <div className="destination">
              <Network name={preview.platform} />
              <label>
                Preview destination
                <select
                  disabled={busy || dirty}
                  value={preview.account_id}
                  onChange={(e) => {
                    setActive(e.target.value);
                    setMessage("");
                  }}
                >
                  {draft.previews.map((p) => (
                    <option value={p.account_id} key={p.account_id}>
                      {p.platform} · {p.name} ({p.author_kind})
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="editorGrid">
              {draft.media &&
                (draft.media.mime === "video/mp4" ? (
                  <video
                    controls
                    src={"/api/v1/assets/" + draft.media.id + "/preview"}
                  />
                ) : (
                  <picture>
                    <img
                      alt="Prepared post"
                      src={"/api/v1/assets/" + draft.media.id + "/preview"}
                    />
                  </picture>
                ))}
              <div>
                {draft.upscaled && (
                  <p>The preview enlarges the original to fit this format.</p>
                )}
                <p>
                  <b>
                    {preview.route === "automatic"
                      ? "Automatic publishing"
                      : preview.route === "manual"
                        ? "Manual export"
                        : preview.route === "reminder"
                          ? "Phone reminder"
                          : "Unavailable"}
                  </b>{" "}
                  {preview.reason}
                </p>
                {draft.caption_source === "ollama" && (
                  <p>
                    Local AI suggestion from your brief. Check facts and names
                    before approval.
                  </p>
                )}
                <form
                  key={
                    draft.id + ":" + draft.version + ":" + preview.account_id
                  }
                  onChange={() => setDirty(true)}
                  onSubmit={edit}
                >
                  <fieldset disabled={busy}>
                    <label>
                      Caption
                      <textarea
                        rows={5}
                        name="text"
                        defaultValue={preview.caption}
                      />
                    </label>
                    <small>
                      {preview.remaining} characters available in the saved
                      preview
                    </small>
                    {preview.platform === "TikTok" &&
                      preview.route === "automatic" && (
                        <fieldset>
                          <legend>Post settings</legend>
                          <label>
                            Audience
                            <select
                              required
                              name="privacy"
                              defaultValue={preview.choices?.privacy ?? ""}
                            >
                              <option disabled value="">
                                Select audience
                              </option>
                              {["private", "friends", "public"].map((v) => (
                                <option key={v}>{v}</option>
                              ))}
                            </select>
                          </label>
                          {(
                            [
                              "comments",
                              "duet",
                              "stitch",
                              "commercial",
                            ] as const
                          ).map((k) => (
                            <label key={k}>
                              <input
                                type="checkbox"
                                name={k}
                                defaultChecked={preview.choices?.[k] ?? false}
                              />{" "}
                              {k === "commercial" ? "Commercial disclosure" : k}
                            </label>
                          ))}
                        </fieldset>
                      )}
                    <div className="actions">
                      <button disabled={!dirty}>Save edits</button>
                      <button
                        type="button"
                        className="quiet"
                        disabled={dirty}
                        onClick={() =>
                          void act(async () => {
                            setDraft(
                              await api<Draft>(
                                "/drafts/" + draft.id + "/prepare",
                                "POST",
                                {
                                  version: draft.version,
                                  account_ids: [preview.account_id],
                                },
                                csrf,
                              ),
                            );
                          })
                        }
                      >
                        Regenerate
                      </button>
                    </div>
                  </fieldset>
                </form>
                {preview.blockers.map((b) => (
                  <p key={b}>{b}</p>
                ))}
              </div>
            </div>
            <div className="next actions">
              {canReturn && (
                <button
                  type="button"
                  className="quiet"
                  disabled={busy || dirty}
                  onClick={() => {
                    setDraft(null);
                    setActive("");
                    setMessage(
                      "Your original draft is saved. Preparing changes will create a new draft.",
                    );
                    window.scrollTo(0, 0);
                  }}
                >
                  Edit content or accounts
                </button>
              )}
              <button
                disabled={busy || dirty}
                onClick={() => {
                  setReview(true);
                  setMessage("");
                  window.scrollTo(0, 0);
                }}
              >
                Review & schedule <Icon name="arrow" />
              </button>
            </div>
          </div>
        ) : (
          <Approval
            key={draft.id + ":" + draft.version}
            draft={draft}
            csrf={csrf}
            dry={dry}
            paused={paused}
            back={() => {
              setReview(false);
              window.scrollTo(0, 0);
            }}
          />
        ))}
      <p role="status">{message}</p>
      {dirty && <p role="status">Save your changes to continue.</p>}
    </section>
  );
}
