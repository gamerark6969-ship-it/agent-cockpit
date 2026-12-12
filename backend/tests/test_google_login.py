import json
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import google_login as login
from app.automation.api import public_router
from app.models import Base, Setting


class GoogleLoginTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        for target, key, value in [
            (login, "SessionLocal", self.sessions), (login.settings, "APP_TOKEN", "recovery"),
            (login.settings, "GOOGLE_OWNER_EMAIL", ""), (login.settings, "GOOGLE_OWNER_SUB", ""),
            (login.cfg, "youtube_client_id", "web-client"), (login.cfg, "youtube_client_secret", "web-secret"),
            (login.cfg, "frontend_url", "https://studio.test"), (login.cfg, "public_base_url", "https://api.test"),
        ]:
            self.enterContext(patch.object(target, key, value))
        app = FastAPI()
        app.include_router(login.router)
        app.include_router(public_router)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.test")
        self.addAsyncCleanup(self.http.aclose)
        self.verifier = secrets.token_urlsafe(32)
        self.profile = {"sub": "owner-id", "email": "owner@gmail.com", "email_verified": True}
        def google(req):
            if req.url.path == "/token":
                return httpx.Response(200, json={"access_token": "google-access"})
            self.assertEqual(req.headers["authorization"], "Bearer google-access")
            return httpx.Response(200, json=self.profile)
        client_type = httpx.AsyncClient
        self.enterContext(patch.object(login.httpx, "AsyncClient", side_effect=lambda **kwargs: client_type(transport=httpx.MockTransport(google))))

    async def provision(self):
        response = await self.http.put("/api/auth/owner", json={"email": "Owner@gmail.com"}, headers={"Authorization":"Bearer recovery"})
        self.assertEqual(response.json(), {"configured": True})
        async with self.sessions() as db:
            self.assertNotIn("gmail", json.dumps((await db.get(Setting, login.OWNER_SETTING_ID)).data))

    async def start(self):
        return await self.http.post("/api/auth/google/start", json={"challenge":login.challenge(self.verifier)})

    async def callback(self):
        url = (await self.start()).json()["authorization_url"]
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query["scope"], ["openid email"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertNotIn("web-secret", url)
        state = query["state"][0]
        async def finish():
            response = await self.http.get("/api/automation/youtube/callback", params={"state":state, "code":"one-time"})
            return parse_qs(urlsplit(response.headers["location"]).fragment)
        first = await finish()
        self.assertEqual(await finish(), {"error":["failed"]})
        return first

    async def test_bootstrap_requires_recovery(self):
        self.assertEqual((await self.start()).status_code, 503)
        for auth in ["", "Bearer studio_session_invalid"]:
            result = await self.http.put("/api/auth/owner", json={"email":"other@gmail.com"}, headers={"Authorization":auth})
            self.assertEqual(result.status_code, 401)
        await self.provision()
        self.profile["email"] = "stranger@gmail.com"
        self.assertEqual(await self.callback(), {"error":["owner"]})

    async def test_browser_bound_exchange_expiry_and_logout(self):
        await self.provision()
        for expire in (True, False):
            ticket = (await self.callback())["ticket"][0]
            async def exchange(verifier):
                return await self.http.post("/api/auth/google/exchange", json={"verifier":verifier,"ticket":ticket})
            self.assertEqual((await exchange(secrets.token_urlsafe(32))).status_code, 401)
            response = await exchange(self.verifier)
            self.assertEqual(response.headers["cache-control"], "no-store")
            token = response.json()["token"]
            self.assertTrue(await login.valid_session(token))
            self.assertEqual((await exchange(self.verifier)).status_code, 401)
            if expire:
                async with self.sessions() as db:
                    await db.execute(update(login.OAuthState).values(expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)))
                    await db.commit()
            else:
                await self.http.post("/api/auth/logout", headers={"Authorization":"Bearer "+token})
            self.assertFalse(await login.valid_session(token))

    def test_owner_claim_authority(self):
        self.assertFalse(login.is_owner(dict(email="owner@other.test",email_verified=True), "email:owner@other.test"))
        self.assertFalse(login.is_owner(dict(email="owner@gmail.com",email_verified=False), "email:owner@gmail.com"))
        self.assertTrue(login.is_owner(dict(sub="123"), "sub:123"))
