# AV Utility

Search YouTube, download video or audio, and convert audio to MP3, with JAWS, NVDA and VoiceOver.

The code is in `source/`. GitHub builds the Windows installer (`AV-Utility-Setup.exe`) and the Mac
installer (`AV-Utility-Mac.pkg`, Apple silicon), installs each one on a real machine, checks it, and
attaches them to a release. The steps are in `.github/workflows/av-utility.yml`.

To make a new version, change `APP_VERSION` in `source/av_utility.py`. Pushes to `main` make a normal
release. Pushes to `av-utility-installers` make a test release.
