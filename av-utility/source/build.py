"""Builds the stand-alone app with PyInstaller. Run on Windows or a Mac."""

import re
import subprocess
import sys

import deno

version = re.search(r'APP_VERSION = "([\d.]+)"', open("av_utility.py", encoding="utf-8").read()).group(1)
sep = ";" if sys.platform == "win32" else ":"
command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
           "--name", "AV Utility", "--icon", "icon.png",
           "--add-binary", f"{deno.find_deno_bin()}{sep}helpers",
           "--collect-all", "imageio_ffmpeg", "--collect-all", "yt_dlp_ejs",
           "--hidden-import", "yt_dlp", "--collect-submodules", "yt_dlp", "--copy-metadata", "yt-dlp", "--hidden-import", "certifi", "--exclude-module", "numpy"]
# yt-dlp updates itself later, so include all of the standard library it might
# start using.
for name in sorted(sys.stdlib_module_names):
    if not name.startswith("_") and name not in ("antigravity", "this", "idlelib", "turtle", "turtledemo",
                                                 "tkinter", "lib2to3", "test"):
        command += ["--hidden-import", name]
if sys.platform == "darwin":
    command += ["--osx-bundle-identifier", "io.github.blindryan.avutility"]
else:
    command += ["--collect-all", "accessible_output2"]
subprocess.run(command + ["av_utility.py"], check=True)

if sys.platform == "darwin":
    app = "dist/AV Utility.app"
    plist = app + "/Contents/Info.plist"
    for key, value in (("CFBundleShortVersionString", version), ("CFBundleVersion", version)):
        subprocess.run(["plutil", "-replace", key, "-string", value, plist], check=True)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app], check=True)
print("Built version", version)
