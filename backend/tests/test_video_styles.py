import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import imageio_ffmpeg
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.automation import styles
from app.automation.models import VideoRun, VideoSeries
from app.automation.service import AutomationService
from app.automation.style_prompt import GUIDE_BYTES, guide_excerpt
from app.config import settings
from app.crypto import encrypt_json
from app.automation.models import YouTubeCredential
from app.models import Base


class StyleApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.enterContext(patch.object(styles, "SessionLocal", self.sessions))
        self.enterContext(patch.object(styles, "dispatch_worker", AsyncMock(return_value=False)))
        app = FastAPI()
        app.include_router(styles.router)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://studio.test",
                                      headers={"Authorization": "Bearer " + settings.APP_TOKEN})
        self.addAsyncCleanup(self.http.aclose)

    async def test_style_run_is_private_idempotent_and_snapshotted(self):
        self.assertEqual((await self.http.get("/api/styles",headers={"Authorization":""})).status_code,401)
        path = "/api/styles/draft"
        guide = {"name":"Ink", "markdown":"Use the sampled dominant palette: #1278BC, #222222, #442244.\n" + "original art direction " * 4096}
        self.assertEqual((await self.http.put(path,json=guide)).status_code,200)
        self.assertEqual((await self.http.get("/api/styles")).json()[0]["markdown"],guide["markdown"])
        request = {"prompt":"A courier departs at noon.", "request_id":str(uuid4())}
        from app.agent import models
        self.enterContext(patch.object(models,"list_generation_models",return_value=["ar-two-test"]))
        self.assertEqual((await self.http.post(path+"/runs",json={**request,"model":"unknown"})).status_code,422)
        request["model"] = "ar-two-test"
        queued = await self.http.post(path+"/runs",json=request)
        self.assertEqual(queued.status_code,201,queued.text)
        run_id = queued.json()["id"]
        self.assertEqual((await self.http.post(path+"/runs",json={**request,"model":None})).status_code,409)
        await self.http.put(path,json={**guide,"markdown":"Edited"})
        self.assertEqual((await self.http.post(path+"/runs",json=request)).json()["id"],run_id)
        self.assertEqual((await self.http.post(path+"/runs",json={**request,"prompt":"Different"})).status_code,409)
        await self.http.post(path+"/runs",json={"prompt":"Another production"})
        async with self.sessions() as db:
            snap = (await db.get(VideoRun,run_id)).style_snapshot
            self.assertEqual(snap["markdown"],guide["markdown"])
            self.assertEqual(await db.scalar(select(func.count()).select_from(VideoSeries)),1)
        scene = {"visual":"City rooftops", "narration":"A young courier stepped onto a quiet city street as the last bells rang across the rooftops."}
        visual = dict(pace="medium",motion="dynamic",subject="human",caption_position="bottom",caption_color="#FFFFFF",
                      palette=["#112233","#223344","#334455"],treatment="ink-diorama",shot_seconds=4)
        manifest = {"title":"Courier","version":1,"description":"The journey", "scenes":[scene]*5,"style":visual}
        generator = AsyncMock(return_value=json.dumps(manifest))
        from app.agent import models
        with patch.object(models,"list_generation_models",return_value=["test"],create=True), patch.object(models,"generate_text",generator):
            series = SimpleNamespace(id=styles.SERIES_ID,brief="",model=None,language="en",style_snapshot=snap)
            actual = await AutomationService(self.sessions)._generate(series,run_id)
        self.assertEqual(actual["style"],{**visual, "palette":["#1278BC","#222222","#442244"]})
        self.assertEqual(generator.await_args.kwargs["model"],"ar-two-test")
        self.assertIn(request["prompt"],generator.await_args.args[0])
        data = json.loads(generator.await_args.args[0].splitlines()[-1])
        self.assertLessEqual(len(data["guide"].encode()), GUIDE_BYTES)
        self.assertEqual(list(data)[-1],"prompt")

    def test_oversized_guide_balances_creative_sections(self):
        topics = ["Art direction","Camera","Lighting","Timing","Captions","Narration","Editing"]
        sections = ["# Opening\nStage the hook.", "## Installation\nSecret build boilerplate " * 20]
        sections.extend(f"## {topic}\n{topic} direction. " + ("Frame detail. " * 1000) for topic in topics)
        sections.append("## Delivery\nHold the final image.")
        guide = "\n".join(sections)
        excerpt = guide_excerpt(guide)
        self.assertEqual(excerpt,guide_excerpt(guide))
        self.assertLessEqual(len(excerpt.encode()),GUIDE_BYTES)
        self.assertNotIn("boilerplate",excerpt)
        for marker in ["Stage the hook.",*topics,"Hold the final image."]:
            self.assertIn(marker,excerpt)

    async def test_automatic_requires_channel_and_snapshots_privacy(self):
        path = "/api/styles/draft"
        await self.http.put(path,json={"name":"Draft","markdown":"An original guide"})
        payload = {"prompt":"Queue a story", "request_id":str(uuid4()),"publish_mode":"automatic","privacy":"unlisted"}
        self.assertEqual((await self.http.post(path+"/runs",json=payload)).status_code,409)
        async with self.sessions() as db:
            db.add(YouTubeCredential(id=1,tokens_enc=encrypt_json({"refresh_token":"test-credential"})))
            await db.commit()
        response = await self.http.post(path+"/runs",json=payload)
        self.assertEqual(response.status_code,201)
        self.assertEqual((await self.http.post(path+"/runs",json={**payload,"privacy":"public"})).status_code,409)
        async with self.sessions() as db:
            run = await db.get(VideoRun,response.json()["id"])
            self.assertEqual((run.style_snapshot["publish_mode"],run.style_snapshot["privacy"]),("automatic","unlisted"))

            run.stage = "render"
            await db.commit()
        service = AutomationService(self.sessions)
        upload = AsyncMock(return_value="fake-id")
        with (
            patch.object(service,"_render",AsyncMock(return_value={"path":"video.mp4","thumbnail_path":"thumb.jpg"})),
            patch.object(service,"_owned_media_path",return_value=Path("video.mp4")),
            patch("app.automation.service.youtube.upload_video",upload),
            patch("app.automation.service.youtube.processing_status",AsyncMock(return_value="ready"))
        ):
            await service._process(await service.claim_one())
        self.assertEqual(upload.await_args.args[2].privacy,"unlisted")
        async with self.sessions() as db:
            self.assertEqual((await db.get(VideoRun,response.json()["id"])).status,"uploaded")

    async def test_oversize_partial_multipart_closes_file(self):
        import tempfile
        spools = []
        def tracked(*args, **kwargs):
            stream = tempfile.SpooledTemporaryFile(*args, **kwargs)
            spools.append(stream)
            return stream
        async def body():
            yield b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="x.mp4"\r\n\r\n'
            yield b"x"*70000
        with patch.object(styles,"MAX_VIDEO",512), patch("starlette.formparsers.SpooledTemporaryFile",side_effect=tracked):
            result = await self.http.post("/api/styles/reference",headers={"Content-Type":"multipart/form-data; boundary=boundary"},content=body())
        self.assertEqual(result.status_code,413)
        self.assertTrue(spools and all(file.closed for file in spools))

    async def test_reference_is_measured_and_editable(self):
        with TemporaryDirectory() as temp:
            video = Path(temp)/"sample.mp4"
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v","error","-f","lavfi","-i",
                            "color=c=red:s=160x240:r=24:d=1","-f","lavfi","-i","color=c=blue:s=160x240:r=24:d=1",
                            "-f","lavfi","-i","sine=frequency=1000:duration=2",
                            "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[out]","-map","[out]","-map","2:a","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
            with video.open("rb") as stream:
                result = await self.http.post("/api/styles/reference",files={"file":("user.mp4",stream,"video/mp4")},
                                              data={"name":"Red study"})
        self.assertEqual(result.status_code,200,result.text)
        draft = result.json()
        self.assertEqual(draft["slug"],"red-study")
        self.assertIn("160 × 240", draft["markdown"])
        self.assertIn("24 fps", draft["markdown"])
        self.assertIn("2.0 seconds", draft["markdown"])
        self.assertRegex(draft["markdown"],r"Candidate picture changes at (?:0.75|1.00|1.25)s")
        self.assertIn("Median RMS",draft["markdown"])
        self.assertIn("8 frames",draft["markdown"])
        self.assertEqual((await self.http.get("/api/styles")).json(),[])
        bad = await self.http.post("/api/styles/reference",files={"file":("bad.mp4",b"bad")},data={"name":"Bad"})
        self.assertEqual(bad.status_code,422)
