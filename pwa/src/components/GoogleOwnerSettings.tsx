import { useEffect, useState } from "react";
import { getToken, getAutomationStatus, apiFetch, type AutomationStatus } from "../lib/api";
import YouTubeConnection from "./YouTubeConnection";
import { btnGhost, inputBase } from "../lib/ui";

export default function GoogleOwnerSettings() {
  const [open, setOpen] = useState(location.hash === "#google-owner");
  const [youtube,setYoutube] = useState<AutomationStatus["youtube"]>();
  const [email,setEmail] = useState("");
  const [busy,setBusy] = useState(false);
  const [message,setMessage] = useState("");
  const reload = async () => { setYoutube((await getAutomationStatus()).youtube); };
  useEffect(() => { if (open) void reload().catch(e => setMessage(e.message)); },[open]);
  return <details id="google-owner" open={open} onToggle={e => setOpen(e.currentTarget.open)} className="studio-disclosure px-3">
    <summary>Google owner settings</summary>
    {open && <div className="space-y-5 pb-4">
      {!getToken().startsWith("studio_session_") && <form className="style-editor" onSubmit={async e => {
        e.preventDefault(); setBusy(true); setMessage("");
        try { await apiFetch("/api/auth/owner",{method:"PUT",body:JSON.stringify({email:email.trim()})}); setEmail(""); setMessage("Google sign-in owner saved."); }
        catch (err) { setMessage(err instanceof Error ? err.message : "Could not save owner."); }
        finally { setBusy(false); }
      }}>
        <label>Owner email<input className={inputBase} required type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="Gmail or Google Workspace address" /></label>
        <button disabled={busy} className={btnGhost}>Save sign-in owner</button>
      </form>}
      <YouTubeConnection youtube={youtube} reload={reload} admin/>
      {message && <p role="status" className="text-sm text-muted">{message}</p>}
    </div>}
  </details>;
}
