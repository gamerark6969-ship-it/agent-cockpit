"""Browser smoke test against a temporary real SQLite backend and the built PWA.

Build pwa in localstudio mode first. Run with a Python containing Playwright
and its Chromium browser; --backend-python selects the backend environment.
"""
import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = """
from local_studio import with_phone_ui
from app.main import app
import uvicorn,sys,threading,time
from pathlib import Path
server = uvicorn.Server(uvicorn.Config(with_phone_ui(app,sys.argv[2]), host='127.0.0.1',port=int(sys.argv[1]),access_log=False))
def watch():
    while not Path(sys.argv[3]).exists():
        time.sleep(.1)
    server.should_exit = True
threading.Thread(target=watch,daemon=True).start()
server.run()
"""


def exercise(origin, token, directory, backend_python, screenshots):
    fixture = directory / "reference.mp4"
    ffmpeg = subprocess.check_output([backend_python, "-c", "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())"], text=True).strip()
    subprocess.run([ffmpeg, "-loglevel","error","-f","lavfi","-i","color=c=red:s=160x240:r=24:d=2","-pix_fmt","yuv420p",str(fixture)],check=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width":360,"height":800}, is_mobile=True, has_touch=True, service_workers="block")
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror",lambda error: errors.append(str(error)))
        page.goto(origin+"/login")
        assert page.get_by_role("link",name="Download Android APK").get_attribute("href").endswith("/Agent-Cockpit.apk")
        page.get_by_text("Owner recovery",exact=True).click()
        page.get_by_label("Access token").fill(token)
        page.get_by_role("button",name="Connect",exact=True).click()
        page.get_by_role("heading",name="Create a video").wait_for()
        page.get_by_text("Add a reference video or import a Markdown guide").click()
        page.get_by_role("button",name="Add reference").click()
        page.get_by_label("Style name").fill("Red study")
        page.get_by_label("Reference video").set_input_files(fixture)
        with page.expect_response(lambda response: response.url.endswith("/api/styles/reference")) as upload:
            page.get_by_role("button",name="Analyze reference").click()
        assert upload.value.status == 200 and "multipart/form-data; boundary=" in upload.value.request.headers["content-type"]
        editor = page.get_by_label("Style guide (Markdown)")
        assert "160 × 240" in editor.input_value()
        page.get_by_role("button",name="Save guide").click()
        page.get_by_text("Style guide saved.").wait_for()
        with page.expect_download() as download:
            page.get_by_role("button",name="Download .md").click()
        assert download.value.suggested_filename == "red-study.md"
        assert "160 × 240" in Path(download.value.path()).read_text(encoding="utf-8")
        page.get_by_role("button",name="All styles").click()
        page.get_by_label("Import existing .md").set_input_files({"name":"red-study.md","mimeType":"text/markdown","buffer":b"# Revised direction"})
        page.once("dialog",lambda dialog: dialog.dismiss())
        page.get_by_role("button",name="Save guide").click()
        page.get_by_text("Replacement cancelled. Your draft is still open.").wait_for()
        assert editor.input_value() == "# Revised direction"
        page.once("dialog",lambda dialog: dialog.accept())
        page.get_by_role("button",name="Save guide").click()
        page.get_by_text("Style guide saved.").wait_for()
        page.goto(origin+"/studio")
        page.get_by_label("Your brief").fill("Follow the first light across a quiet market.")
        page.get_by_label("Production style").select_option("red-study")
        if screenshots:
            screenshots.mkdir(parents=True,exist_ok=True)
            for width in (360,390):
                page.set_viewport_size({"width":width,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
                page.screenshot(path=screenshots/f"composer-{width}.png")
        with page.expect_response(lambda r: r.url.endswith("/red-study/runs")) as run:
            page.get_by_role("button",name="Create video",exact=True).click()
        assert run.value.status == 201
        page.get_by_text("Follow the first light across a quiet market.").wait_for()
        page.get_by_role("button",name="Setup",exact=True).click()
        page.get_by_role("button",name="Connect with Google").wait_for()
        assert not page.get_by_label("Google Web application client JSON").is_visible()
        page.goto(origin+"/settings#google-owner")
        page.get_by_label("Owner email").fill("studio-smoke@gmail.com")
        page.get_by_role("button",name="Save sign-in owner").click()
        page.get_by_text("Google sign-in owner saved.").wait_for()
        page.goto(origin+"/login")
        page.route("https://accounts.google.com/**",lambda route: route.fulfill(body="OAuth handoff captured"))
        page.get_by_role("button", name="Continue with Google").click()
        page.wait_for_url("https://accounts.google.com/**")
        assert not errors, errors
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-python",default=sys.executable)
    parser.add_argument("--screenshots",type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, socket.socket() as listen:
        directory=Path(temp)
        listen.bind(("127.0.0.1",0))
        port=listen.getsockname()[1]
        listen.close()
        origin=f"http://127.0.0.1:{port}"
        token=secrets.token_urlsafe(32)
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","USERPROFILE","HOME","APPDATA","LOCALAPPDATA","LANG","LD_LIBRARY_PATH"}}
        env.update(APP_TOKEN=token,CONNECTOR_SECRET=secrets.token_urlsafe(32),DATABASE_URL="sqlite+aiosqlite:///"+(directory/"smoke.db").as_posix(),BACKGROUND_WORKER_ENABLED="false",AUTOMATION_ENABLED="false",KEEPALIVE_ENABLED="false",AUTOMATION_STORAGE_DIR=str(directory/"media"),AUTOMATION_PUBLIC_BASE_URL=origin,AUTOMATION_FRONTEND_URL=origin,AUTOMATION_YOUTUBE_CLIENT_ID="fixture.apps.googleusercontent.com",AUTOMATION_YOUTUBE_CLIENT_SECRET="fixture")
        server=subprocess.Popen([args.backend_python,"-c",LAUNCH,str(port),str(ROOT.parent/"pwa"/"dist"),str(directory/"stop")],cwd=ROOT,env=env)
        try:
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError("Backend exited before readiness")
                try:
                    with urlopen(origin+"/api/health",timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            exercise(origin,token,directory,args.backend_python,args.screenshots)
            print("PASS Markdown round trip, collision cancellation, video reference, composer run and OAuth handoff")
        finally:
            (directory/"stop").touch()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
