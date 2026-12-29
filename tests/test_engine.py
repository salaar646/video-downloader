"""Exercise installed yt-dlp extractors, format selection and local file handling offline."""

import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from yt_dlp.extractor.youtube import YoutubeIE, YoutubeTabIE

import engine


class LinkTests(unittest.TestCase):
    def test_youtube_urls_match_installed_extractor(self):
        for url in (
            "https://www.youtube.com/watch?v=abcdef12345",
            "https://youtube.com/shorts/abcdef12345",
            "https://youtu.be/abcdef12345",
        ):
            with self.subTest(url=url):
                self.assertEqual(engine.validate_url(f"  {url}  "), url)
                self.assertTrue(YoutubeIE.suitable(url))
        # Watch URLs that also identify a playlist are initially routed to Tab.
        self.assertTrue(YoutubeTabIE.suitable("https://www.youtube.com/watch?v=abcdef12345&list=example"))

    def test_reject_unsafe_or_malformed_urls(self):
        for url in (
            None, "", "file:///etc/passwd", "ftp://example.org/a", "//example.org",
            "https://user:pass@example.org", "http://example.org:65536",
            "https://example.org\\@other.com", "https://example.org/\nfile",
            "http://localhost./test", "http://host.local", "https://10.20.30.40",
            "http://127.1", "http://2130706433", "http://0x7f.0.0.1", "http://[::1]",
            "http://[::ffff:192.168.1.100]", "http://169.254.169.254",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                engine.validate_url(url)


class SelectionTests(unittest.TestCase):
    def test_skip_playlists_and_live_streams_before_download(self):
        with engine._SingleVideo({"quiet": True}) as ydl:
            for result in ({"_type": "playlist"}, {"_type": "multi_video"},
                           {"is_live": True}, {"live_status": "is_upcoming"}):
                with self.subTest(result=result), self.assertRaises(ValueError):
                    ydl.process_ie_result(result)

    def test_quality_uses_best_available_under_cap_and_prefers_mp4(self):
        def stream(name, height, ext, video, audio):
            return {
                "format_id": name, "height": height, "ext": ext,
                "url": f"https://example.org/{name}.{ext}",
                "vcodec": video, "acodec": audio,
            }

        for quality, expected in (
            ("best", "hi+a"), ("1080", "medium+a"), ("720", "medium+a"),
            ("480", "low"), ("audio", "a"),
        ):
            with self.subTest(quality=quality), engine._SingleVideo({
                "quiet": True, **engine._format_options(quality),
            }) as ydl:
                result = ydl.process_ie_result({
                    "id": "sample", "title": "Sample",
                    "formats": [
                        stream("hi", 2160, "webm", "vp9", "none"),
                        stream("medium", 720, "mp4", "avc1", "none"),
                        stream("medium2", 720, "webm", "vp9", "none"),
                        stream("low", 360, "webm", "vp9", "opus"),
                        stream("a", None, "m4a", "none", "aac"),
                    ],
                }, download=False)
                self.assertEqual(result["format_id"], expected)


class FileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_repeated_title_cannot_escape_or_overwrite(self):
        source = self.folder / "media.mp4"
        source.write_bytes(b"first")
        title = "../../unsafe:name"
        first = engine._publish(source, title, self.folder)
        source.unlink()
        source.write_bytes(b"second")
        with patch.object(Path, "hardlink_to", side_effect=OSError):
            second = engine._publish(source, title, self.folder)
        self.assertEqual(first.parent, self.folder)
        self.assertEqual(second.parent, self.folder)
        self.assertEqual(first.read_bytes(), b"first")
        self.assertEqual(second.read_bytes(), b"second")

    @patch("engine.shutil.which", return_value="ffmpeg")
    def test_cancellation_cleans_partials(self, _which):
        cancelled = Event()

        def interrupt(ydl, url, download):
            work = Path(ydl.params["paths"]["home"])
            (work / "media.mp4.part").write_bytes(b"incomplete")
            cancelled.set()
            ydl.params["progress_hooks"][0]({"status": "downloading"})

        with patch.object(engine._SingleVideo, "extract_info", interrupt), self.assertRaises(InterruptedError):
            engine.download("https://example.org/v", "best", self.folder, lambda data: None, cancelled)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
