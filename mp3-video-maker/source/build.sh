#!/bin/sh
# Builds MP3 Video Maker.exe with MinGW-w64 (64-bit), for example on Linux or in MSYS2.
set -e
x86_64-w64-mingw32-windres app.rc -O coff -o app_res.o
x86_64-w64-mingw32-g++ -municode -mwindows -O2 -std=c++17 -Wall -Wno-misleading-indentation -static \
  -o "MP3 Video Maker.exe" mp3videomaker.cpp app_res.o \
  -lmfplat -lmfreadwrite -lmfuuid -lwindowscodecs -lole32 -loleaut32 -loleacc \
  -lcomctl32 -lcomdlg32 -lshell32 -lshlwapi -luuid -lgdi32
