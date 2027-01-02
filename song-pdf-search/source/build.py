"""Builds the stand-alone app with PyInstaller. Run on Windows or a Mac."""
import re
import subprocess
import sys

NAME = "Song PDF Search"
version = re.search(r'APP_VERSION = "([\d.]+)"', open("song_pdf_search.py", encoding="utf-8").read()).group(1)
command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
           "--name", NAME, "--icon", "icon.png", "--exclude-module", "numpy",
           "--collect-all", "pypdfium2", "--collect-all", "pypdfium2_raw"]
if sys.platform == "darwin":
    command += ["--osx-bundle-identifier", "io.github.blindryan.songpdfsearch"]
else:
    command += ["--collect-all", "accessible_output2", "--collect-all", "winrt"]
subprocess.run(command + ["song_pdf_search.py"], check=True)
if sys.platform == "darwin":
    app = f"dist/{NAME}.app"
    for key, value in (("CFBundleShortVersionString", version), ("CFBundleVersion", version),
                       ("NSDownloadsFolderUsageDescription", "To find your song PDFs and add them.")):
        subprocess.run(["plutil", "-replace", key, "-string", value, app + "/Contents/Info.plist"], check=True)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app], check=True)
