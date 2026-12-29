"""Prepare Dropframe's private environment and start the local web app."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv


ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
WINDOWS = os.name == "nt"
PYTHON = ENV / ("Scripts/python.exe" if WINDOWS else "bin/python")


def install(*args):
    subprocess.run(
        [PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *args],
        check=True,
    )


def works(name):
    path = shutil.which(name)
    if not path:
        return False
    try:
        flag = "--version" if name == "node" else "-version"
        version = subprocess.check_output([path, flag], stderr=subprocess.DEVNULL, timeout=10)
        return name != "node" or int(version.lstrip(b"v").split(b".")[0]) >= 22
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def ensure_tools(names, package, binary_dir, description):
    if all(map(works, names)):
        return
    # Keep the tool wheels separate from the app's Python dependencies.
    # Run only bundled executables. Some generic wheels contain a downloader.
    target = ENV / "tools" / package
    directory = target / binary_dir
    message = f"Install {description} on your PATH, then run Dropframe again."
    if not directory.is_dir():
        print(f"Setting up {description} for Dropframe...", flush=True)
        try:
            install("--only-binary=:all:", "--no-deps", "--target", target, package)
        except subprocess.CalledProcessError:
            sys.exit(message)
    if not all(shutil.which(name, path=str(directory)) for name in names):
        sys.exit(message)
    os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")
    if not all(map(works, names)):
        sys.exit(message)


def main():
    if sys.version_info < (3, 11):
        sys.exit("Dropframe needs Python 3.11 or newer from https://www.python.org/downloads/")
    os.chdir(ROOT)
    stamp = ENV / "installed-requirements.txt"
    if not PYTHON.is_file():
        print("Creating a private Python environment for Dropframe...", flush=True)
        venv.create(ENV, with_pip=True)
        stamp.unlink(missing_ok=True)
    requirements = (ROOT / "requirements.txt").read_bytes()
    if not stamp.exists() or stamp.read_bytes() != requirements:
        install("-r", "requirements.txt")
        stamp.write_bytes(requirements)

    ensure_tools(("ffmpeg", "ffprobe"), "ffmpeg-binaries==1.1.0",
                 "ffmpeg/binaries/bin" if WINDOWS else "ffmpeg/binaries", "FFmpeg and ffprobe")
    ensure_tools(("node",), "nodejs-wheel-binaries==24.19.0",
                 "nodejs_wheel" if WINDOWS else "nodejs_wheel/bin", "Node.js 22+")
    return subprocess.call([PYTHON, "server.py", *sys.argv[1:]])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Setup failed. Check that Python includes venv and pip.\n{error}")
