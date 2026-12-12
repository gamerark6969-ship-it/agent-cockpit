"""Google owner sign-in and short-lived, browser-bound authorization handoffs."""
import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from .automation.config import automation_settings as cfg
from .automation.models import OAuthState
from .automation.youtube import GOOGLE_AUTH, GOOGLE_TOKEN, client_settings
from .config import settings
from .crypto import decrypt_json, encrypt_json
from .db import SessionLocal
from .models import Setting

router = APIRouter(prefix="/api/auth")
SESSION_PREFIX = "studio_session_"


def challenge(value: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).rstrip(b"=").decode()


def environment_owner() -> str:
    if settings.GOOGLE_OWNER_SUB:
        return "sub:" + settings.GOOGLE_OWNER_SUB.strip()
    if settings.GOOGLE_OWNER_EMAIL:
        return "email:" + settings.GOOGLE_OWNER_EMAIL.strip().lower()
    return ""


# Row 1 contains user-editable preferences. The recovery-only owner binding
# lives in its own encrypted row and is never merged into those preferences.
OWNER_SETTING_ID = 2


async def owner_key(db) -> str:
    configured = environment_owner()
    if configured:
        return configured
    row = await db.get(Setting, OWNER_SETTING_ID)
    return decrypt_json(row.data.get("binding")).get("owner", "") if row else ""


class OwnerBinding(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@router.put("/owner")
async def configure_owner(body: OwnerBinding, request: Request):
    header = request.headers.get("Authorization", "")
    if not secrets.compare_digest(header.encode(), ("Bearer " + settings.APP_TOKEN).encode()):
        raise HTTPException(401, "Owner recovery credential required.")
    if environment_owner():
        raise HTTPException(409, "The server environment already supplies the owner identity.")
    async with SessionLocal() as db:
        owner = "email:" + body.email.lower()
        await db.merge(Setting(id=OWNER_SETTING_ID, data={"binding": encrypt_json({"owner": owner})}))
        await db.commit()
    return {"configured": True}


def is_owner(profile: dict, owner: str) -> bool:
    if owner.startswith("sub:"):
        return bool(profile.get("sub")) and owner == "sub:" + str(profile["sub"])
    email = str(profile.get("email") or "").lower()
    return (profile.get("email_verified") is True and bool(email)
            and (email.endswith("@gmail.com") or bool(profile.get("hd")))
            and owner == "email:" + email)


def digest(owner, kind, value):
    return hashlib.sha256(f"studio/{kind}/{owner}/{value}".encode()).hexdigest()


async def remember(db, owner, kind, value, lifetime):
    now = datetime.now(timezone.utc)
    await db.execute(delete(OAuthState).where(OAuthState.expires_at <= now))
    db.add(OAuthState(state_hash=digest(owner, kind, value), expires_at=now + lifetime))
    await db.commit()


def matches(owner, kind, value):
    return (OAuthState.state_hash == digest(owner, kind, value), OAuthState.expires_at > datetime.now(timezone.utc))


async def consume(db, owner, kind, value):
    result = await db.execute(delete(OAuthState).where(*matches(owner, kind, value)))
    await db.commit()
    return result.rowcount == 1


async def valid_session(token):
    if not token.startswith(SESSION_PREFIX) or len(token) > 100:
        return False
    async with SessionLocal() as db:
        owner = await owner_key(db)
        return bool(owner) and bool(await db.scalar(select(OAuthState.state_hash).where(*matches(owner, "session", token))))


class Start(BaseModel):
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Exchange(BaseModel):
    ticket: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    verifier: str = Field(pattern=r"^[A-Za-z0-9_-]{43,128}$")


@router.post("/google/start")
async def start(body: Start):
    async with SessionLocal() as db:
        client, _ = await client_settings(db)
        owner = await owner_key(db)
        if not owner or not cfg.studio_url or not cfg.callback_url or not client:
            raise HTTPException(503, "Google sign-in needs the server owner identity, Google Web client and public URLs configured.")
        verifier = secrets.token_urlsafe(48)
        state = "login." + encrypt_json({"challenge": body.challenge, "verifier": verifier})
        await remember(db, owner, "state", state, timedelta(minutes=10))
    params = dict(client_id=client[0], redirect_uri=cfg.callback_url, response_type="code",
                  scope="openid email", prompt="select_account", state=state,
                  code_challenge=challenge(verifier), code_challenge_method="S256")
    return {"authorization_url": GOOGLE_AUTH + "?" + urlencode(params)}


async def google_callback(code, state, error):
    if not cfg.studio_url:
        raise HTTPException(503, "Configure the frontend URL.")
    login = cfg.studio_url.removesuffix("/studio") + "/login"
    outcome = {"error": "cancelled" if error == "access_denied" else "failed"}
    async with SessionLocal() as db:
        owner = await owner_key(db)
        if owner and len(state) < 2048 and await consume(db, owner, "state", state) and code and not error:
            data = decrypt_json(state[6:])
            client, _ = await client_settings(db)
            if client and data.get("verifier") and data.get("challenge"):
                try:
                    async with httpx.AsyncClient(timeout=15) as http:
                        tokens = await http.post(GOOGLE_TOKEN, data=dict(code=code, client_id=client[0],
                            client_secret=client[1], redirect_uri=cfg.callback_url, grant_type="authorization_code",
                            code_verifier=data["verifier"]))
                        tokens.raise_for_status()
                        profile = await http.get("https://openidconnect.googleapis.com/v1/userinfo",
                            headers={"Authorization": "Bearer " + tokens.json()["access_token"]})
                        profile.raise_for_status()
                        if is_owner(profile.json(), owner):
                            ticket = secrets.token_urlsafe(32)
                            await remember(db, owner, "ticket", ticket + "." + data["challenge"], timedelta(minutes=2))
                            outcome = {"ticket": ticket}
                        else:
                            outcome = {"error": "owner"}
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    pass
    return RedirectResponse(login + "#" + urlencode(outcome), status_code=303, headers={"Cache-Control": "no-store"})


@router.post("/google/exchange")
async def exchange(body: Exchange):
    async with SessionLocal() as db:
        owner = await owner_key(db)
        if not owner or not await consume(db, owner, "ticket", body.ticket + "." + challenge(body.verifier)):
            raise HTTPException(401, "Sign-in expired. Continue with Google again.")
        token = SESSION_PREFIX + secrets.token_urlsafe(32)
        await remember(db, owner, "session", token, timedelta(days=7))
    return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})


@router.post("/logout", status_code=204)
async def logout(request: Request):
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if token.startswith(SESSION_PREFIX):
        async with SessionLocal() as db:
            await consume(db, await owner_key(db), "session", token)
