# Dropframe

[Open the downloader](https://salaar646.github.io/video-downloader/) · [Download the desktop ZIP](https://github.com/salaar646/video-downloader/archive/refs/heads/main.zip)

Save videos you own or have permission to download. Follow the source site’s terms. No account, API key, subscription or rented server is required.

| Source | Where to use it | Output |
| --- | --- | --- |
| Direct link to an MP4, WebM, MOV or other supported video file | Browser or desktop | Original file |
| Public YouTube videos, Shorts, Vimeo and [other supported sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) | Desktop | Best available video, up to 1080p, 720p or 480p, or MP3 audio |

**Why desktop?** GitHub Pages serves static files. A browser can only read files whose host permits cross-origin requests. The desktop app runs the site extractors and media tools on your computer, using your internet connection and disk. Dropframe has no hosted download proxy. Normal data charges and GitHub Pages usage limits apply.

## Start the desktop app

1. Install [Python 3.11 or newer](https://www.python.org/downloads/) with pip and venv. On Debian or Ubuntu you may need the matching `python3-venv` package.
2. Extract the ZIP above into a writable folder. Open that folder.
3. **Windows** — double-click `Start Windows.bat` or run `py -3 start.py`. **macOS or Linux** — open a terminal in the folder and run `python3 start.py`.
4. Leave the terminal open. Use the tab marked **Desktop active**. If the browser doesn't open, copy the local address printed by the launcher. Paste a single public link, select Video or Audio, and click Download.
5. Find completed files under `Downloads/Dropframe` in your home directory. Press Ctrl+C in the terminal to stop the app.

The first run installs dependencies in a private `.venv`. For best results install current [FFmpeg and ffprobe](https://ffmpeg.org/download.html) and [Node.js 22+](https://nodejs.org/) on your PATH. If missing, the launcher tries platform wheels from PyPI. On Apple Silicon prefer native FFmpeg since the fallback may require Rosetta. If a wheel is unavailable or can't run, install the indicated tool on your PATH and restart.

## Limits and troubleshooting

- Browser mode uses **Video → Best quality** to save the original. HTTPS links work best. If the source blocks browser access or the file exceeds 512 MB, use your browser's Save Video As command on the original or try desktop.
- Desktop picks available streams under the selected resolution when height metadata exists. It doesn't upscale or resize a direct file. It prefers MP4 and may save WebM, MKV or another source format. Audio uses MP3 at a target of 192 kbps.
- Some providers restrict requests by account, IP, region or rate. Extractors change over time. A listed site doesn't guarantee any particular link will work. Private or DRM-protected media, live streams, playlists and authentication workflows are outside the app's scope.
- A cancelled transfer may take time to stop during extraction or FFmpeg processing. Keep enough free space for the input tracks and merged file.
- If a site changes, check for a newer Dropframe version. Maintainers can update the yt-dlp pin in `requirements.txt`, run the tests below, and check an authorized sample from that site.

## Architecture and security

```text
GitHub Pages (main/docs)
  └─ Browser → direct media host → browser downloads

start.py → isolated Python environment → server.py on 127.0.0.1
  └─ Same UI → local job → engine.py → yt-dlp + Node → media host
                                     → FFmpeg → Downloads/Dropframe
```

- **UI** — `docs/` contains plain HTML, CSS, JavaScript, fonts and artwork. No build step, third-party scripts, analytics or link history. The local server marks the HTML as desktop mode. The public page never calls a local service.
- **Local API** — one worker per running instance. POST `/api/download` accepts JSON with `url` and `quality` (`best`, `1080`, `720`, `480` or `audio`). GET `/api/status` reports progress and the last result in memory. POST `/api/cancel` accepts an empty JSON object. A busy worker rejects new requests with HTTP 409.
- **Storage** — each job gets a temporary directory. The worker publishes completed media with a sanitized name and numeric suffix on collision. No database, cloud storage or background queue.
- **Trust boundary** — use only trusted links on your own computer. Host and Origin checks restrict browser requests. Initial URL checks reject credentials, unsupported schemes and local IP literals. They do not sandbox DNS, redirects or extractor requests. Do not expose this API through a tunnel, a public host or a shared network. Media providers can see requests and IP addresses. Keep download tools current.

## Development and deployment

With Python, FFmpeg, ffprobe and Node available, run from the repository root on Linux or macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python server.py --no-browser --port 8765
```

Check `/api/status` on the printed address for an idle response before the first job. To test just the Pages version, run `python3 -m http.server 3765 --bind 127.0.0.1 --directory docs`. The test suite generates a one-second synthetic clip locally and checks the MP4 and MP3 streams with ffprobe. It checks YouTube routing offline. Live site availability depends on your network and the provider.

GitHub Pages serves the root of the `gh-pages` branch. That branch contains only the contents of `main:docs`. Desktop users get the full `main` ZIP. No GitHub Actions runner processes media.

To publish a website change after testing and pushing `main`, run the commands below from a clean, up-to-date `main` checkout. Check the Pages branch for independent edits before publishing. These commands create a new Pages commit without switching branches.

```sh
git fetch origin gh-pages
parent=$(git rev-parse FETCH_HEAD)
tree=$(git rev-parse HEAD:docs)
page=$(git commit-tree "$tree" -p "$parent" -m "Publish Dropframe from $(git rev-parse --short HEAD)")
git push origin "$page":refs/heads/gh-pages
```

## Credits

Powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/) and [Node.js](https://nodejs.org/). [Manrope](docs/Manrope-LICENSE.txt) is bundled under the SIL Open Font License. Platform marks are from [Simple Icons](https://simpleicons.org/) and belong to their respective owners. Dropframe is independent of the listed platforms.
