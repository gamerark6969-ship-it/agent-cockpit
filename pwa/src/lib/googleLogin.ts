import { API_BASE, setToken } from "./api";

const VERIFIER = "google_login_verifier";
const DESTINATION = "google_login_destination";

function base64url(bytes: Uint8Array) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

async function post(path: string, body: object) {
  const response = await fetch(API_BASE + "/api/auth/google/" + path, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body), cache: "no-store", redirect: "error",
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Google sign-in failed.");
  return result;
}

export async function beginGoogleLogin(destination: string) {
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  const result = await post("start", { challenge: base64url(new Uint8Array(digest)) });
  const next = new URL(result.authorization_url);
  if (next.origin !== "https://accounts.google.com") throw new Error("Unexpected Google sign-in address.");
  sessionStorage.setItem(VERIFIER, verifier);
  sessionStorage.setItem(DESTINATION, destination);
  window.location.assign(next.href);
}

export async function finishGoogleLogin(ticket: string) {
  const verifier = sessionStorage.getItem(VERIFIER);
  const destination = sessionStorage.getItem(DESTINATION) || "/";
  sessionStorage.removeItem(VERIFIER);
  sessionStorage.removeItem(DESTINATION);
  if (!verifier) throw new Error("Sign in again in the browser where you opened Studio.");
  const result = await post("exchange", { ticket, verifier });
  setToken(result.token);
  return /^\/(?!\/)/.test(destination) && !destination.includes("\\") ? destination : "/";
}
