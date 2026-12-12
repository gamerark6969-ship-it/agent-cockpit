"""Generate one synthetic, private review draft with the real CPU video worker."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def check_preview():
    from app.automation.models import VideoRun
    from app.automation.service import AutomationService
    from app.automation.styles import Guide, RunInput, create_style_run, save
    from app.db import SessionLocal, engine

    model = "local/" + os.environ["LOCAL_LLM_MODEL"]
    guide = Guide(name="Dusk ink", markdown=(
        "Draw a single expressive person in flat black ink against layered painted scenery. "
        "Use ink-diorama, a slow camera, a held reaction, and short bottom captions. "
        "Use a restrained palette of slate #183440, sage #80978A and honey #ECC477."
    ))
    brief = (
        "Invent a gentle story about a bell maker helping a lost traveller find a bridge in the fog. "
        "Use exactly five scenes, with 17 to 19 spoken words in each narration. "
        "Return a JSON object with version (integer 1), title, description, tags (array of strings), "
        "style, and scenes (array). Each scene has narration and visual as strings. "
        "For example a style object is "
        '{"palette":["#183440","#80978A","#ECC477"],"pace":"slow","motion":"subtle",'
        '"subject":"human","caption_position":"bottom","caption_color":"#FFF2DD",'
        '"treatment":"ink-diorama","shot_seconds":4}.'
    )
    try:
        await save("dusk-ink", guide)
        queued = await create_style_run("dusk-ink", RunInput(prompt=brief, model=model))
        worker = AutomationService()
        claimed = await worker.claim_one()
        if claimed != queued["id"]:
            raise RuntimeError("The isolated worker did not claim the synthetic draft")
        await worker._process(claimed)
        async with SessionLocal() as session:
            run = await session.get(VideoRun, claimed)
            if run.status != "review" or run.youtube_video_id or run.youtube_url:
                raise RuntimeError(f"Draft status={run.status} stage={run.stage} error={run.error}")
            if run.style_snapshot["model"] != model or run.style_snapshot["markdown"] != guide.markdown:
                raise RuntimeError("Draft lost the selected model or style")
            data = run.render_data
            path = Path(data["path"])
            captions = path.with_name("captions.srt").read_text(encoding="utf-8")
            info = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)
            ]))
            streams = {stream["codec_type"]: stream for stream in info["streams"]}
            video, audio = streams["video"], streams["audio"]
            runtime = float(info["format"]["duration"])
            if ((video["width"], video["height"]) != (360, 640) or video["codec_name"] != "h264"
                    or audio["codec_name"] != "aac" or not 29.9 <= runtime <= 60.1
                    or data["checks"]["full_decode"] != "passed" or "-->" not in captions
                    or data["checks"]["audio"] != "real_narration"
                    or run.manifest["style"]["treatment"] != "ink-diorama"):
                raise RuntimeError("Generated media failed video, audio, captions, or style checks")
            print(json.dumps({
                "model": model, "status": run.status, "scenes": len(run.manifest["scenes"]),
                "treatment": run.manifest["style"]["treatment"], "seconds": runtime,
                "size": [video["width"], video["height"]], "codecs": [video["codec_name"], audio["codec_name"]],
                "captions": captions.count("-->"), "decode": data["checks"]["full_decode"],
                "speech": sorted(set(data["checks"]["caption_timing"])),
            }))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="style-video-smoke-") as directory:
        root = Path(directory)
        os.environ.update(
            DATABASE_URL="sqlite+aiosqlite:///" + (root / "draft.db").as_posix(),
            AUTOMATION_STORAGE_DIR=str(root / "media"),
            AUTOMATION_GITHUB_TOKEN="", AUTOMATION_S3_ENDPOINT="",
            LOCAL_LLM_ENABLED="true", LOCAL_LLM_BASE_URL="http://127.0.0.1:11434",
            LOCAL_LLM_MODEL="qwen2.5:1.5b", VIDEO_TTS_MODE="offline",
            VIDEO_WIDTH="360", VIDEO_HEIGHT="640", VIDEO_FPS="12",
        )
        from app.main import run_migrations
        run_migrations()
        asyncio.run(check_preview())
