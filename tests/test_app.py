"""End-to-end tests use a generated clip and a loopback-only fixture."""
import http.client
import json
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import server


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        cls.downloads = root / "out"
        run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
             "color=size=320x240:color=blue:duration=1", "-f", "lavfi", "-i",
             "anullsrc=duration=1", "-c:v", "mpeg4", "-c:a", "aac", str(root / "clip.mp4")],
            check=True)
        cls.app = server.create_server(folder=cls.downloads)
        cls.addClassCleanup(cls.app.server_close)
        Thread(target=cls.app.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.app.shutdown)
        cls.assets = root

    def request(self, path, data=None, **headers):
        conn = http.client.HTTPConnection(self.app.host, timeout=5)
        self.addCleanup(conn.close)
        headers.setdefault("Origin", self.app.origin)
        headers.setdefault("Content-Type", "application/json")
        conn.request("POST" if data else "GET", path, json.dumps(data) if data else None, headers)
        response = conn.getresponse()
        return response.status, response.read()

    def test_local_ui_and_isolation(self):
        self.assertIn(b'data-mode="desktop"', self.request("/")[1])
        self.assertEqual(404, self.request("/../server.py")[0])
        self.assertEqual(403, self.request("/api/status", Host="example.com")[0])
        body = {"url": "http://localhost/clip.mp4", "quality": "best"}
        self.assertEqual(403, self.request("/api/download", body, Origin="https://example.com")[0])
        self.assertEqual(400, self.request("/api/download", body)[0])
        self.assertEqual(403, self.request("/api/download", body, **{"Content-Type":"text/plain"})[0])

    def test_real_video_and_audio(self):
        clip = self.app.origin + "/clip.mp4"
        # Only this test can serve and accept our own loopback fixture.
        with patch("server.SITE", self.assets), patch("engine.validate_url", return_value=clip):
            for quality, suffix, streams in [("best", ".mp4", {"video", "audio"}),
                                              ("audio", ".mp3", {"audio"})]:
                data = {"url": clip, "quality": quality}
                self.assertEqual(202, self.request("/api/download", data)[0])
                self.app.jobs.worker.join(timeout=30)
                job = json.loads(self.request("/api/status")[1])
                self.assertEqual("done", job["phase"], job)
                path = self.downloads / job["title"]
                self.assertEqual(suffix, path.suffix)
                types = check_output(["ffprobe", "-v", "error", "-show_entries",
                                      "stream=codec_type", "-of", "csv=p=0", path], text=True)
                self.assertEqual(streams, set(types.splitlines()))


if __name__ == "__main__":
    unittest.main()
