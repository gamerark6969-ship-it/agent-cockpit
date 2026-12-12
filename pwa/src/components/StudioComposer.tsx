import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getStyles, runStyle, type VideoStyle, type Visibility, type PublishMode } from "../pages/Styles";
import { btnPrimary } from "../lib/ui";

type ComposerProps = { openRun: (id: string) => void; models: string[]; modelLabel: (name: string) => string };

export default function StudioComposer({openRun, models, modelLabel}: ComposerProps) {
  const [styles,setStyles] = useState<VideoStyle[]>([]);
  const [slug,setSlug] = useState("");
  const [prompt,setPrompt] = useState("");
  const [publishMode,setPublishMode] = useState<PublishMode>("review");
  const [privacy,setPrivacy] = useState<Visibility>("private");
  const [model,setModel] = useState("");
  const [busy,setBusy] = useState(false);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState("");
  useEffect(() => {
    let alive = true;
    getStyles().then(rows => {
      if (alive) { setStyles(rows); setSlug(rows[0]?.slug || ""); }
    }).catch(e => { if (alive) setError(e.message); }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  },[]);
  return <form className="creative-composer" onSubmit={async event => {
    event.preventDefault();
    if (busy || !slug || !prompt.trim()) return;
    setBusy(true); setError("");
    try { const run = await runStyle(slug,prompt.trim(),publishMode,privacy,models.includes(model) ? model : undefined); openRun(run.id); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not start production."); setBusy(false); }
  }}>
    <label htmlFor="video-brief">Your brief</label>
    <textarea id="video-brief" required maxLength={16000} rows={4} value={prompt} onChange={e => setPrompt(e.target.value)} placeholder="Describe the story you want to tell…" />
    <div className="composer-style-heading"><label htmlFor="creative-style">Production style</label><Link to="/styles">Style library ↗</Link></div>
    {styles.length ? <select id="creative-style" value={slug} onChange={e => setSlug(e.target.value)}>
      {styles.map(style => <option key={style.slug} value={style.slug}>{style.name}</option>)}
    </select> : loading ? <p>Loading styles…</p> : !error && <Link className="composer-import" to="/styles">Add a reference video or import a Markdown guide →</Link>}
    <details className="composer-publishing"><summary>Advanced options <span>{publishMode === "review" ? "Review" : "Auto-upload"} · {privacy}</span></summary>
      <label>Generation model<select value={models.includes(model) ? model : ""} onChange={e => setModel(e.target.value)}>
        <option value="">Automatic</option>
        {models.map(name => <option key={name} value={name}>{modelLabel(name)}</option>)}
      </select></label>
      <label>Upload mode<select value={publishMode} onChange={e => setPublishMode(e.target.value as PublishMode)}><option value="review">Review before upload</option><option value="automatic">Auto-upload to YouTube</option></select></label>
      <label>Video visibility<select value={privacy} onChange={e => setPrivacy(e.target.value as Visibility)}><option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select></label>
    </details>
    {error && <p role="alert" className="text-del">{error}</p>}
    <button className={btnPrimary} disabled={busy || !slug || !prompt.trim()}>{busy ? "Queueing video…" : "Create video"}<span aria-hidden="true">↗</span></button>
  </form>;
}
