# MP3 Video Maker
Version 1.3, for Windows 10 and 11, 64-bit.

**Download:** [MP3-Video-Maker.zip](https://blindryan.github.io/downloads/MP3-Video-Maker.zip) (the program and a short guide). Extract it and run `MP3 Video Maker.exe`. Nothing needs installing.

## What this is

MP3 Video Maker turns a song (MP3, WAV, M4A, FLAC or WMA) into an MP4 video you can upload to YouTube. The video shows a picture with the song's title. Every control is a standard Windows control, so JAWS, NVDA and Narrator read everything, and Tab and the arrow keys work everywhere.

When you choose a song, the program listens to it (tempo, loudness and tone) and suggests 10 original pictures in colours that suit its feel. Each picture comes with a description of what it shows, so you can choose one without seeing it. You can also use your own JPG or PNG, or a plain background.

It uses the H.264 video and AAC audio encoders built into Windows (Media Foundation), so there's no ffmpeg or anything else to install.

If Windows says "Windows protected your PC" when you run the program, choose **More info**, then **Run anyway**. The program isn't code-signed.

## The window, in Tab order

Alt plus the letter in brackets jumps to a control.

- **Song file (Alt+S)** and **Browse for song (Alt+B)**: choosing a song fills in the title and the save location, and starts analyzing the song. The status line says "Analyzing your song", then you hear a beep and the Picture list gets the focus.
- **Analyze song for picture ideas (Alt+Z)**: runs the analysis again, for example after typing or pasting a song's path.
- **Picture (Alt+P)**: a list. Arrow up and down; each item says what the picture shows. The 10 ideas are: sound wave and equalizer bars (both drawn from your song's actual loudness), sun over mountains, starry night, vinyl record, ripples, soft stage lights, electric guitar, stage spotlights and flowing waves. After them come **Plain background** and **My own picture file**.
- **Picture description (Alt+D)**: the full description of the selected picture, to read line by line.
- **Browse for picture (Alt+I)**: use your own JPG, PNG, BMP or GIF. It's fitted to the video without stretching.
- **New picture ideas (Alt+N)**: the same 10 ideas in different colours and layouts, with new descriptions to match.
- **Save thumbnail (Alt+H)**: saves the picture with the title as a 1280 by 720 JPG for YouTube's custom thumbnail.
- **Title shown on the video (Alt+T)**: starts as the song's file name. With a picture, the title goes on a dark strip along the bottom; with a plain background it's large in the middle. Leave it empty for no text.
- **Background color (Alt+G)**: for the plain background: black, dark blue, dark grey, dark green, dark red or purple.
- **Save video as (Alt+A)** and **Choose where (Alt+W)**: starts as the song's name and folder, ending in .mp4.
- **Make video (Alt+M or Enter)**, **Cancel (Alt+C)** and **Close (Alt+O)**.
- **Progress** and **Status**: the status line is announced as it changes: the percent done, then "Done". A message then asks whether to open the folder.

Tip: you can drag a song onto `MP3 Video Maker.exe`, or use **Open with**, and the song is filled in when it starts.

## Video details

1920 by 1080 (full HD), H.264 at 2 frames per second, AAC audio at 192 kbps, in an MP4 file. That's what YouTube recommends for a still picture with music. A 4-minute song takes well under a minute.

## Pictures and copyright

The picture ideas are drawn by the program itself from simple shapes and colours, so they're yours to use anywhere, including YouTube.

## Source code

The `source` folder has everything needed to build the program:

- `mp3videomaker.cpp`: the window, song analysis decoding and video encoding (Win32, Media Foundation, WIC).
- `art.hpp`: the song analysis (tempo, loudness, tone) and the 10 picture designs with their descriptions. It's plain C++ with no Windows calls.
- `app.rc`, `app.manifest`: version information and the manifest for modern Windows controls.
- `build.sh`: builds `MP3 Video Maker.exe` with MinGW-w64.
