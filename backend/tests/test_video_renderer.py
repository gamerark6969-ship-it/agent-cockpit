import math
import os
import struct
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.video_renderer import render_video, validate_manifest


class VideoRendererTests(unittest.IsolatedAsyncioTestCase):
    def test_bad_story_is_rejected(self):
        for manifest in ({}, {"scenes":[]}, {"scenes":[{"narration":""}]}):
            with self.assertRaises(ValueError):
                validate_manifest(manifest)

    async def test_real_mp4_encoding_and_full_decode(self):
        # A tone stands in for the network speech provider in this encoding test.
        async def fixture_speech(text, path, voice):
            with wave.open(str(path),"wb") as audio:
                audio.setparams((1,2,8000,0,"NONE","not compressed"))
                audio.writeframes(b"".join(struct.pack("<h",int(5000*math.sin(2*math.pi*220*i/8000))) for i in range(8000)))
            return 1.0,[{"text":"Test","start":0.0,"duration":1.0}],"test-fixture"
        with TemporaryDirectory() as directory, patch.dict(os.environ,{"VIDEO_WIDTH":"160","VIDEO_HEIGHT":"288","VIDEO_FPS":"2"}), patch("app.video_renderer._speech",fixture_speech):
            result = await render_video({"title":"An original story","scenes":[{"narration":"This is a test scene.","visual":"A quiet town"}]},Path(directory))
            self.assertGreater(Path(result["path"]).stat().st_size,1000)
            self.assertTrue(Path(result["thumbnail_path"]).is_file())
            self.assertEqual(result["checks"]["full_decode"],"passed")
            self.assertEqual(result["duration_seconds"],30)
            from app.video_renderer import _command, _ffmpeg
            track = Path(directory) / "track.mp3"
            await _command(_ffmpeg(), "-f", "lavfi", "-i", "sine=frequency=880:duration=0.4", str(track))
            mixed = await render_video({"scenes": [{"narration": "Test"}]}, Path(directory), music_path=track)
            self.assertEqual(mixed["checks"]["music"], "uploaded")
            sample = await _command(_ffmpeg(), "-ss", "10", "-i", mixed["path"], "-t", "0.1",
                                    "-map", "0:a", "-ac", "1", "-ar", "8000", "-f", "s16le", "-")
            self.assertGreater(max(abs(v[0]) for v in struct.iter_unpack("<h", sample)), 100)

    def test_visual_profiles_control_subject_camera_and_caption(self):
        from app.video_renderer import _frame
        from app.video_story_art import visual_settings
        scene = {"setting": "forest", "action": "discover", "prop": "key"}
        ink = visual_settings({"treatment": "ink-diorama"})
        etched = visual_settings({"treatment": "etched-storybook"})
        def render(settings, clock=0, words=()):
            return _frame(scene, settings, clock, words, 144, 256, 0)
        self.assertNotEqual(render(ink).tobytes(), render(etched).tobytes())
        sample = {"palette": ["#133955", "#ACC56A"], "pace": "fast", "motion": "dynamic"}
        custom = visual_settings(sample)
        self.assertNotEqual(render(custom, 2).tobytes(), render(etched, 2).tobytes())
        self.assertNotEqual(render(custom, 2).tobytes(), render(custom, .5).tobytes())
        words = [{"text": "Look up", "start": 0, "duration": 1}]
        from PIL import ImageChops
        top = visual_settings({**sample, "caption_position": "top"})
        box = ImageChops.difference(render(top), render(top, words=words)).getbbox()
        self.assertLess(box[3], 256*.28)
        self.assertEqual(render(top, 2, words).tobytes(), render(top, 2).tobytes())
