"""Finds the helper programs AV Utility uses, and keeps yt-dlp up to date.

YouTube changes often, so yt-dlp needs updating more often than AV Utility.
The installed app can't use pip. Instead it downloads yt-dlp from PyPI into
the user's settings folder and uses that copy when it is newer than the one
that came with the app.
"""

import hashlib
import importlib
import importlib.metadata
import importlib.util
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.request
import zipfile
from importlib.machinery import PathFinder

FROZEN = getattr(sys, "frozen", False)
PACKAGES = ("yt_dlp", "yt_dlp_ejs")


def data_folder():
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "AV Utility")
    os.makedirs(folder, exist_ok=True)
    return folder


def _version_key(text):
    return tuple(int(n) for n in re.findall(r"\d+", text or ""))


def bundled_version():
    try:
        return importlib.metadata.version("yt-dlp")
    except Exception:
        return ""


def _pointer():
    return os.path.join(data_folder(), "yt-dlp-version.txt")


def updated_copy():
    """(version, folder) of a downloaded yt-dlp that is newer than ours."""
    try:
        with open(_pointer(), encoding="utf-8") as f:
            version = f.read().strip()
    except OSError:
        return None
    folder = os.path.join(data_folder(), "yt-dlp", version)
    if (re.fullmatch(r"[\d.]+", version) and os.path.isdir(os.path.join(folder, "yt_dlp"))
            and _version_key(version) > _version_key(bundled_version())):
        return version, folder
    return None


class _Finder:
    """Loads yt-dlp from one folder, ahead of the copy inside the app."""

    def __init__(self, folder):
        self.folder = folder

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in PACKAGES:
            return None
        return PathFinder.find_spec(name, path if "." in name else [self.folder])


def _forget():
    for name in list(sys.modules):
        if name.split(".")[0] in PACKAGES:
            del sys.modules[name]


def import_yt_dlp(folder=None):
    """Import the newest yt-dlp we have, falling back to the one in the app."""
    if folder is None and FROZEN:
        found = updated_copy()
        folder = found[1] if found else None
    if folder:
        finder = _Finder(folder)
        sys.meta_path.insert(0, finder)
        try:
            return importlib.import_module("yt_dlp")
        except Exception:
            sys.meta_path.remove(finder)
            _forget()
    return importlib.import_module("yt_dlp")


def _get(url):
    context = ssl.create_default_context()
    try:
        import certifi

        context.load_verify_locations(certifi.where())
    except ImportError:
        pass
    with urllib.request.urlopen(url, timeout=60, context=context) as reply:
        return reply.read()


def _unpack_wheel(name, version, folder):
    path = f"{name}/{version}" if version else name
    info = json.loads(_get(f"https://pypi.org/pypi/{path}/json"))
    wheel = next(u for u in info["urls"] if u["filename"].endswith("-none-any.whl"))
    data = _get(wheel["url"])
    if hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
        raise RuntimeError("the download was damaged")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(folder, [n for n in z.namelist() if n.split("/")[0] in PACKAGES])
    return info["info"]


def update(force=False):
    """Download the newest yt-dlp. Returns its version, or None if up to date."""
    latest = json.loads(_get("https://pypi.org/pypi/yt-dlp/json"))["info"]
    version = latest["version"]
    current = updated_copy()
    have = current[0] if current else bundled_version()
    if not force and _version_key(version) <= _version_key(have):
        return None
    if not re.fullmatch(r"[\d.]+", version):
        raise RuntimeError("unexpected version number")
    root = os.path.join(data_folder(), "yt-dlp")
    temp = os.path.join(root, "new")
    shutil.rmtree(temp, ignore_errors=True)
    os.makedirs(temp)
    try:
        _unpack_wheel("yt-dlp", version, temp)
        # The matching YouTube helper scripts.
        for need in latest.get("requires_dist") or []:
            m = re.match(r"yt-dlp-ejs\s*==\s*([\w.]+)", need)
            if m:
                _unpack_wheel("yt-dlp-ejs", m.group(1), temp)
        # Try it in a separate run of the app before switching to it.
        command = [sys.executable] + ([] if FROZEN else [os.path.abspath(sys.argv[0])])
        test = subprocess.run(command + ["--check-yt-dlp", temp], timeout=180,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if test.returncode != 0:
            raise RuntimeError("the new version needs a newer AV Utility")
        final = os.path.join(root, version)
        shutil.rmtree(final, ignore_errors=True)
        os.replace(temp, final)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    with open(_pointer(), "w", encoding="utf-8") as f:
        f.write(version)
    return version


def check(folder):
    """Exit code for --check-yt-dlp: 0 when that copy loads and is the one used."""
    try:
        module = import_yt_dlp(folder)
        if not os.path.realpath(module.__file__).startswith(os.path.realpath(folder)):
            return 1
        with module.YoutubeDL({"quiet": True}) as ydl:
            ydl.get_info_extractor("Youtube")
        return 0
    except Exception:
        return 1


def find_deno():
    """Deno runs the small scripts YouTube needs. yt-dlp calls it for us."""
    name = "deno.exe" if os.name == "nt" else "deno"
    if FROZEN:
        path = os.path.join(sys._MEIPASS, "helpers", name)
        if os.path.isfile(path):
            return path
    try:
        import deno

        return deno.find_deno_bin()
    except Exception:
        return shutil.which("deno")
