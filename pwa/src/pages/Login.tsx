import { androidApkUrl } from "../lib/ui";
import { beginGoogleLogin, finishGoogleLogin } from "../lib/googleLogin";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { API_BASE, clearToken, getToken, setToken } from "../lib/api";
import { btnGhost, btnPrimary, inputBase } from "../lib/ui";

export default function Login() {
  const navigate = useNavigate();
  const returnTo = useLocation().state?.returnTo;
  const destination = typeof returnTo === "string" && /^\/(?!\/)/.test(returnTo) && !returnTo.includes("\\") ? returnTo : "/";
  const [existing, setExisting] = useState(getToken);
  const [value, setValue] = useState("");
  const [error, setError] = useState("");

  const [busy, setBusy] = useState(false);
  const handled = useRef(false);
  useEffect(() => {
    if (handled.current) return;
    const params = new URLSearchParams(window.location.hash.slice(1));
    if (!params.has("ticket") && !params.has("error")) return;
    handled.current = true;
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    const ticket = params.get("ticket");
    if (!ticket) {
      const reason = params.get("error");
      setError(reason === "owner" ? "This Google account does not own this workspace."
        : reason === "cancelled" ? "Sign-in cancelled." : "Google sign-in failed. Please try again.");
      return;
    }
    setBusy(true);
    void finishGoogleLogin(ticket).then(path => navigate(path, {replace: true}))
      .catch(e => setError(e instanceof Error ? e.message : "Google sign-in failed."))
      .finally(() => setBusy(false));
  }, [navigate]);

  const connect = async (candidate: string) => {
    const token = candidate.trim();
    if (!token) {
      setError("Paste your APP_TOKEN to continue.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/models`, {
        headers: { Authorization: `Bearer ${token}` }, cache: "no-store", redirect: "error",
      });
      if (response.status === 401 || response.status === 403) {
        setError("That access token was rejected. Check your APP_TOKEN and try again.");
        return;
      }
      if (!response.ok || !Array.isArray((await response.json()).models)) throw new Error();
      setToken(token);
      navigate(destination, { replace: true });
    } catch {
      setError("Could not verify the token. Check your connection to the backend and try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="safe-top safe-bottom flex min-h-dvh flex-col justify-center px-6">
      <div className="login-brand"><span className="brand-mark" aria-hidden="true" /><span>Agent Cockpit</span></div>
      <div className="mb-7"><h1 className="text-4xl font-bold tracking-tight">Sign in</h1>
        <p className="mt-2 text-sm text-muted">Open your private Studio with your Google account.</p>
      </div>

      <button type="button" disabled={busy} className={btnPrimary} onClick={() => {
        setBusy(true); setError("");
        void beginGoogleLogin(destination).catch(e => {
          setError(e instanceof Error ? e.message : "Could not reach Google sign-in."); setBusy(false);
        });
      }}>{busy ? "Connecting…" : "Continue with Google"}</button>
      {error ? <p role="alert" id="login-error" className="mt-2 text-sm text-del">{error}</p> : null}
      <details className="mt-6"><summary className="cursor-pointer text-sm text-muted">Owner recovery</summary>
      {existing ? (
        <div className="mb-6 rounded-xl border border-line bg-surface px-3.5 py-3">
          <p className="text-xs text-muted">A token is already saved on this device.</p>
        </div>
      ) : null}

      <form onSubmit={event => { event.preventDefault(); if (!busy) void connect(value); }}>
      <label htmlFor="access-token" className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-faint">
        Access token
      </label>
      <input
        id="access-token"
        disabled={busy}
        aria-describedby={error ? "login-error" : undefined}
        className={inputBase}
        type="password"
        inputMode="text"
        autoComplete="off"
        placeholder="APP_TOKEN"
        value={value}
        onChange={(e) => {
          setValue(e.target.value);
          setError("");
        }}
      />


      <div className="mt-4 flex flex-col gap-2">
        <button type="submit" disabled={busy} className={btnPrimary}>
          {busy ? "Connecting…" : "Connect"}
        </button>
        {existing ? (
          <>
            <button type="button" disabled={busy} className={btnGhost} onClick={() => void connect(existing)}>
              Continue with saved token
            </button>
            <button
              type="button"
              disabled={busy}
              className="py-2 text-xs text-faint transition-colors active:text-muted"
              onClick={() => {
                clearToken();
                setExisting("");
                setValue("");
              }}
            >
              Clear saved token
            </button>
          </>
        ) : null}
      </div>
      </form>
      </details>
      <a className={btnGhost+" mt-3"} href={androidApkUrl}>Download Android APK</a>
    </div>
  );
}
