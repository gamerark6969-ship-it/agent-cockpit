import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "../lib/api";
import { btnGhost, btnPrimary, inputBase, textareaBase } from "../lib/ui";

export type VideoStyle = { slug: string; name: string; markdown: string };
export const getStyles = () => apiFetch<VideoStyle[]>("/api/styles");
export type Visibility = "private" | "unlisted" | "public";
export type PublishMode = "review" | "automatic";
// A lost response can follow a committed run. Keep its request ID until a
// successful response, including across a reload in the same browser tab.
const retryIds = new Map<string, string>();
const submissions = new Map<string, Promise<{id: string}>>();

export async function runStyle(slug: string, prompt: string, publish_mode: PublishMode = "review", privacy: Visibility = "private", model?: string) {
  const payload = {prompt, publish_mode, privacy, model};
  const signature = JSON.stringify([slug, payload]);
  let key = signature;
  if (window.isSecureContext) {
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(signature)));
    key = "studio:pending-run:" + Array.from(digest, n => n.toString(16).padStart(2, "0")).join("");
  }
  const active = submissions.get(key);
  if (active) return active;

  let requestId = retryIds.get(key);
  try { if (window.isSecureContext) requestId ??= sessionStorage.getItem(key) ?? undefined; } catch { /* Storage can be disabled. */ }
  if (!requestId) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, n => n.toString(16).padStart(2,"0")).join("");
    requestId = [hex.slice(0,8), hex.slice(8,12), hex.slice(12,16), hex.slice(16,20), hex.slice(20)].join("-");
  }
  retryIds.set(key, requestId);
  try { if (window.isSecureContext) sessionStorage.setItem(key, requestId); } catch { /* In-memory retries still work. */ }

  const submission = apiFetch<{id: string}>("/api/styles/" + encodeURIComponent(slug) + "/runs", {
    method: "POST", body: JSON.stringify({...payload, request_id: requestId}),
  }).then(run => {
    retryIds.delete(key);
    try { if (window.isSecureContext) sessionStorage.removeItem(key); } catch { /* Storage can be disabled. */ }
    return run;
  }).finally(() => submissions.delete(key));
  submissions.set(key, submission);
  return submission;
}

export default function Styles() {
  const navigate = useNavigate();
  const [styles, setStyles] = useState<VideoStyle[]>([]);
  const [selected, setSelected] = useState<VideoStyle | null>(null);
  const [draft, setDraft] = useState(false);
  const [upload, setUpload] = useState(false);
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => { getStyles().then(setStyles).catch(e => setError(e.message)).finally(() => setLoading(false)); }, []);
  async function act(work: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : "Request failed."); }
    finally { setBusy(false); }
  }
  async function importGuide(file: File) {
    if (file.size > 1024 * 1024) throw new Error("Choose a Markdown file smaller than 1 MiB.");
    const markdown = await file.text();
    if (!markdown.trim() || markdown.length > 262144) throw new Error("Choose a guide containing 1–262,144 characters.");
    const stem = file.name.replace(/\.(?:md|markdown)$/i, "");
    const slug = stem.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0,80).replace(/^-+|-+$/g, "") || "style";
    setSelected({slug, name:stem.trim().slice(0,120) || "Style", markdown});
    setDraft(true); setNotice("Review the imported guide, then save it to your library.");
  }
  function downloadGuide(guide: VideoStyle) {
    const url = URL.createObjectURL(new Blob([guide.markdown], {type:"text/markdown;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url; link.download = guide.slug + ".md";
    document.body.appendChild(link); link.click(); link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  return <main className="workspace-page style-library">
    <header><h1>Style library</h1>{!selected && !upload && <button className={btnPrimary} onClick={() => setUpload(true)}>Add reference</button>}</header>
    {!selected && !upload && <label className={btnGhost+" relative mb-4 cursor-pointer focus-within:outline"}>
      Import existing .md<input className="sr-only" type="file" accept=".md,.markdown,text/markdown" disabled={busy} onChange={e => {
        const document = e.target.files?.[0]; e.target.value = "";
        if (document) void act(() => importGuide(document));
      }} />
    </label>}
    {error && <p role="alert" className="text-del">{error}</p>}
    {notice && <p role="status" className="text-accent">{notice}</p>}
    {upload ? <form className="style-editor" onSubmit={e => { e.preventDefault(); if (!file) return;
      void act(async () => {
        const body = new FormData(); body.append("file", file); body.append("name", name.trim());
        const guide = await apiFetch<VideoStyle>("/api/styles/reference",{method:"POST",body});
        setSelected(guide); setDraft(true); setUpload(false); setFile(null); setName(""); setNotice("Review the extracted guide, then save it to your library.");
      });
    }}>
      <h2>Add a reference video</h2>
      <label>Style name<input className={inputBase} value={name} onChange={e => setName(e.target.value)} required /></label>
      <label>Reference video<input type="file" accept="video/*" required onChange={e => setFile(e.target.files?.[0] || null)} /></label>
      <button className={btnPrimary} disabled={busy || !file || !name.trim()}>{busy ? "Analyzing video…" : "Analyze reference"}</button>
      <button type="button" disabled={busy} className={btnGhost} onClick={() => setUpload(false)}>Cancel</button>
    </form> : selected ? <div className="style-editor">
      <button disabled={busy} className={btnGhost} onClick={() => { setSelected(null); setDraft(false); setNotice(""); setPrompt(""); }}>← All styles</button>
      <h2>{selected.name}</h2>
      <button className={btnGhost} onClick={() => downloadGuide(selected)}>Download .md</button>
      {!draft && <form className="style-editor" onSubmit={e => { e.preventDefault(); void act(async () => {const run = await runStyle(selected.slug,prompt.trim()); navigate("/studio?run="+encodeURIComponent(run.id));});}}>
        <label>Video brief<textarea required className={textareaBase} value={prompt} onChange={e => setPrompt(e.target.value)} placeholder="What should the new video be about?" /></label>
        <button className={btnPrimary} disabled={busy || !prompt.trim()}>Create video</button>
      </form>}
      <details open={draft || undefined} className="studio-disclosure"><summary>Edit style guide</summary><form className="style-editor" onSubmit={e => { e.preventDefault(); void act(async () => {
        if (draft) {
          const existing = (await getStyles()).find(style => style.slug === selected.slug);
          if (existing && !window.confirm('Replace the saved guide "' + existing.name + '" at /style ' + selected.slug + '?')) {
            setNotice("Replacement cancelled. Your draft is still open."); return;
          }
        }
        await apiFetch("/api/styles/"+encodeURIComponent(selected.slug),{method:"PUT",body:JSON.stringify({name:selected.name,markdown:selected.markdown})});
        setStyles(await getStyles()); setDraft(false); setNotice("Style guide saved.");
      });}}>
        {draft && <label>Style command<input required className={inputBase} pattern="[a-z0-9]+(-[a-z0-9]+)*" maxLength={80} value={selected.slug} onChange={e => setSelected({...selected,slug:e.target.value.toLowerCase()})}/></label>}
        <label>Name<input required maxLength={120} className={inputBase} value={selected.name} onChange={e => setSelected({...selected,name:e.target.value})} /></label>
        <label>Style guide (Markdown)<textarea required className={textareaBase+" min-h-64 font-mono"} value={selected.markdown} onChange={e => setSelected({...selected,markdown:e.target.value})} /></label>
        <button className={btnGhost} disabled={busy}>Save guide</button>
      </form></details>
    </div> : loading ? <p>Loading styles…</p> : styles.length ? styles.map(style => <button key={style.slug} className="library-row" onClick={() => {setSelected({...style}); setNotice(""); setError("");}}>
      <span><strong>{style.name}</strong><small>/style {style.slug}</small></span><span aria-hidden="true">↗</span></button>) : !error && <div className="studio-empty"><h2>No reference videos yet</h2><p>Add a video to extract its style guide and use it for a new production.</p></div>}
  </main>;
}
