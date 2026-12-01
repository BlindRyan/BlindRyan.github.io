#!/bin/sh
# Builds PS22 Accessible Mixer.exe with MinGW-w64 (64-bit).
set -e
x86_64-w64-mingw32-windres mixer.rc -O coff -o mixer_res.o
x86_64-w64-mingw32-gcc -municode -mwindows -O2 -Wall -o "PS22 Accessible Mixer.exe" mixer.c mixer_res.o -lcomctl32 -lshell32
