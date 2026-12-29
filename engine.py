"""One-shot media downloads for the local app."""

import ipaddress
import re
import shutil
import socket
from collections.abc import Callable
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from urllib.parse import urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.utils import MEDIA_EXTENSIONS, sanitize_filename


def validate_url(url: str) -> str:
    """Reject unsafe schemes, credentials and local literals at input time.

    This is a local tool for trusted user-supplied URLs. DNS, redirects and
    extractor subrequests are outside the scope of this input check.
    """
    invalid = "Enter a public HTTP or HTTPS video link."
    if not isinstance(url, str):
        raise ValueError(invalid)
    url = url.strip()
    if re.search(r"[\s\x00-\x1f\x7f\\]", url):
        raise ValueError(invalid)
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").encode("idna").decode().lower().rstrip(".")
        port = parts.port
    except ValueError:
        raise ValueError(invalid) from None
    if (parts.scheme not in ("http", "https") or parts.username is not None
            or not host or "%" in host or port == 0):
        raise ValueError(invalid)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Also catch shortened, octal and hexadecimal IPv4 forms.
        try:
            address = ipaddress.ip_address(socket.inet_aton(host))
        except OSError:
            if ("." not in host or not re.fullmatch(r"[a-z0-9.-]+", host)
                    or host.endswith((".localhost", ".local", ".internal", ".home.arpa"))):
                raise ValueError(invalid) from None
            return url
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if not address.is_global or address.is_multicast:
        raise ValueError(invalid)
    return url


class _SingleVideo(YoutubeDL):
    def process_ie_result(self, ie_result, download=True, extra_info=None):
        # noplaylist chooses the video on a watch URL with a list parameter.
        # Explicit playlist URLs can still expand unless stopped here.
        if ie_result.get("_type") in ("playlist", "multi_video"):
            raise ValueError("Use a single video link instead of a playlist.")
        if ie_result.get("is_live") or ie_result.get("live_status") in ("is_live", "is_upcoming"):
            raise ValueError("Wait for the live stream to finish before downloading.")
        return super().process_ie_result(ie_result, download, extra_info)


def _format_options(quality: str) -> dict:
    if quality == "audio":
        return {
            "format": "ba/b",
            "postprocessors": [{
                "key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192",
            }],
        }
    if quality not in ("best", "1080", "720", "480"):
        raise ValueError("Choose a supported quality.")
    # Allow unknown heights for direct files with no resolution metadata.
    limit = "" if quality == "best" else f"[height<=?{quality}]"
    return {
        "format": f"bv*{limit}+ba/b{limit}/bv{limit}",
        "format_sort": ["res", "ext:mp4:m4a"],
        "merge_output_format": "mp4/mkv",
    }


def _publish(source: Path, title: str, folder: Path) -> Path:
    stem = sanitize_filename(title).encode()[:160].decode(errors="ignore").strip(" .")
    if not stem or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", stem):
        stem = "video"
    for index in count(1):
        suffix = "" if index == 1 else f" ({index})"
        destination = folder / f"{stem}{suffix}{source.suffix}"
        try:
            # Atomic, no overwrite, and no second copy of a large file.
            destination.hardlink_to(source)
        except FileExistsError:
            continue
        except OSError:
            # Some removable drives do not support hard links.
            try:
                output = destination.open("xb")
            except FileExistsError:
                continue
            try:
                with output, source.open("rb") as data:
                    shutil.copyfileobj(data, output)
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
        return destination


def download(url: str, quality: str, folder: Path, progress: Callable[[dict], None],
             cancelled: Event) -> Path:
    url = validate_url(url)
    options = _format_options(quality)

    def check_cancelled():
        if cancelled.is_set():
            raise InterruptedError("Download cancelled.")

    def report(data):
        check_cancelled()
        downloading = data["status"] == "downloading"
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        received = data.get("downloaded_bytes") or 0
        progress({
            "title": data["info_dict"].get("title") or "Video",
            "phase": "downloading" if downloading else "processing",
            "percent": min(100, 100 * received / total) if downloading and total else None,
            "speed": data.get("speed") if downloading else None,
        })

    check_cancelled()
    if not shutil.which("ffmpeg"):
        raise RuntimeError("Install FFmpeg to merge video and audio or produce MP3.")
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder, prefix=".download-") as work:
        options.update({
            "paths": {"home": work},
            "outtmpl": "media.%(ext)s",
            "noplaylist": True,
            "overwrites": False,
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "socket_timeout": 20,
            "skip_unavailable_fragments": False,
            "js_runtimes": {"deno": {}, "node": {}},
            "progress_hooks": [report],
            "postprocessor_hooks": [report],
        })
        with _SingleVideo(options) as ydl:
            result = ydl.extract_info(url, download=True)
        check_cancelled()
        files = (result or {}).get("requested_downloads") or []
        if len(files) != 1 or not files[0].get("filepath"):
            raise RuntimeError("The source did not return a single media file.")
        media = Path(files[0]["filepath"]).resolve()
        allowed = ("mp3",) if quality == "audio" else (*MEDIA_EXTENSIONS.video, "ts", "mpeg", "m2ts", "vob")
        if (media.parent != Path(work) or media.suffix[1:].lower() not in allowed
                or not media.is_file() or not media.stat().st_size):
            raise RuntimeError("The source did not produce a supported media file.")
        return _publish(media, result.get("title") or "Video", folder)
