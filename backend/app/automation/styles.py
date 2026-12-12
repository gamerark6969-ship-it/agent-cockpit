"""Private, editable video style library and manual review runs."""
import asyncio
import re
import subprocess
from typing import Annotated, Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser, MultiPartException

from ..crypto import decrypt_json
from ..db import SessionLocal
from ..models import new_id
from ..security import require_token
from .api import _run_out
from .dispatch import dispatch_worker
from .models import VideoRun, VideoSeries, VideoStyle, YouTubeCredential
from .style_reference import analyze_reference

router = APIRouter(prefix="/api/styles", dependencies=[Depends(require_token)])
MAX_VIDEO = 64 * 1024 * 1024
ANALYZER = asyncio.Lock()
SERIES_ID = str(uuid5(NAMESPACE_URL, "urn:studio:manual-style-runs"))
Slug = Annotated[str, Path(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Guide(BaseModel):
    name: Name
    markdown: str = Field(min_length=1, max_length=262144)


class RunInput(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]
    request_id: UUID | None = None
    model: str | None = Field(default=None, min_length=1, max_length=160)
    publish_mode: Literal["review", "automatic"] = "review"
    privacy: Literal["private", "unlisted", "public"] = "private"


def insert_for(db, model):
    return (postgresql if db.bind.dialect.name == "postgresql" else sqlite).insert(model)


@router.get("")
async def styles():
    async with SessionLocal() as db:
        rows = await db.scalars(select(VideoStyle).order_by(VideoStyle.name, VideoStyle.slug))
        return [{"slug":row.slug, "name":row.name, "markdown":row.markdown} for row in rows]


@router.put("/{slug}")
async def save(slug: Slug, guide: Guide):
    if not guide.markdown.strip():
        raise HTTPException(422, "Enter a production guide.")
    async with SessionLocal() as db:
        values = guide.model_dump()
        insert = insert_for(db, VideoStyle).values(slug=slug, **values)
        await db.execute(insert.on_conflict_do_update(index_elements=["slug"], set_=values))
        await db.commit()
    return {"slug": slug, **values}


class ReferenceTooLarge(MultiPartException):
    """Trigger multipart parser cleanup for a partial spooled upload."""


@router.post("/reference")
async def reference(request: Request):
    if not request.headers.get("content-type","").lower().startswith("multipart/form-data"):
        raise HTTPException(415, "Upload a multipart video file.")
    if ANALYZER.locked():
        raise HTTPException(429, "Another reference is being analyzed. Try again shortly.")
    async def limited_body():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_VIDEO + 65536:
                raise ReferenceTooLarge("Reference exceeds the 64 MiB limit.")
            yield chunk
    async with ANALYZER:
        try:
            form = await MultiPartParser(request.headers, limited_body(), max_files=1, max_fields=1).parse()
        except ReferenceTooLarge as exc:
            raise HTTPException(413, exc.message) from exc
        except (MultiPartException, ValueError) as exc:
            raise HTTPException(422, "Choose a video and a style name.") from exc
        try:
            upload, name = form.get("file"), form.get("name")
            if not isinstance(upload, UploadFile) or not isinstance(name,str) or not 0 < len(name.strip()) <= 120:
                raise HTTPException(422, "Choose a video and a style name (1–120 characters).")
            if upload.size is None or upload.size > MAX_VIDEO:
                raise HTTPException(413, "Reference exceeds the 64 MiB limit.")
            name = name.strip()
            try:
                markdown = await asyncio.to_thread(analyze_reference, upload.file, name)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(422, "Could not decode this video within the analysis time limit.") from exc
            return {"slug": re.sub(r"[^a-z0-9]+","-",name.lower())[:80].strip("-") or "reference", "name":name, "markdown":markdown}
        finally:
            await form.close()


@router.post("/{slug}/runs", status_code=201)
async def create_style_run(slug: Slug, payload: RunInput):
    run_id = str(uuid5(NAMESPACE_URL, "urn:studio:request:" + str(payload.request_id))) if payload.request_id else new_id()
    async with SessionLocal() as db:
        guide = await db.get(VideoStyle, slug)
        if not guide:
            raise HTTPException(404, "Style not found.")
        existing = await db.get(VideoRun, run_id)
        if payload.model and not existing:
            from ..agent.models import list_generation_models
            if payload.model not in list_generation_models():
                raise HTTPException(422, "Choose an available generation model.")
        if payload.publish_mode == "automatic" and not existing:
            channel = await db.get(YouTubeCredential, 1)
            if not channel or not decrypt_json(channel.tokens_enc).get("refresh_token"):
                raise HTTPException(409, "Connect a YouTube channel before choosing automatic publishing.")
        series = insert_for(db, VideoSeries).values(id=SERIES_ID, name="Style drafts", brief="Manual productions from saved guides.",
            enabled=False, publish_times=[], publish_mode="review", privacy="private")
        await db.execute(series.on_conflict_do_nothing(index_elements=["id"]))
        snap = {"slug": slug, "name": guide.name, "markdown": guide.markdown, "prompt": payload.prompt,
                "publish_mode": payload.publish_mode, "privacy": payload.privacy, "model": payload.model}
        insert = insert_for(db, VideoRun).values(id=run_id, series_id=SERIES_ID, title=payload.prompt[:100], style_snapshot=snap)
        created = await db.execute(insert.on_conflict_do_nothing(index_elements=["id"]))
        await db.commit()
        run = await db.get(VideoRun, run_id)
        saved = run.style_snapshot or {}
        if (saved.get("slug"), saved.get("prompt"), saved.get("publish_mode","review"), saved.get("privacy","private"), saved.get("model")) != (
            slug, payload.prompt, payload.publish_mode, payload.privacy, payload.model
        ):
            raise HTTPException(409, "This request ID was used for another production.")
        result = await _run_out(run)
    result["worker_dispatched"] = await dispatch_worker() if created.rowcount else False
    return result
