AV Utility
==========
(formerly Simple Accessible YouTube Downloader)

A small program for searching YouTube and downloading videos or audio,
made to work well with JAWS, NVDA and Narrator. Every control is a standard
Windows control with a label, and everything works from the keyboard.


What you need
-------------
1. Windows, and Python 3.11 or newer from python.org. During install, tick
   "Add python.exe to PATH".
2. FFmpeg, for HD video and MP3. setup.bat installs it for you.


Setting up
----------
1. Unzip this folder somewhere, for example in Documents.
2. Run setup.bat once. It installs wxPython, yt-dlp, FFmpeg and the
   speech library, and puts an AV Utility shortcut on your desktop.
   If Windows says it protected your PC, choose More info, then Run anyway.
3. Open AV Utility from the desktop, or run start.bat.
   Keep the folder where it is, because the shortcut points to it.


Using it
--------
The program opens in the search box. Type what you want and press Enter.
Focus moves to the results list and the number of results is spoken.
Each result reads as: title, channel, length, views.

Press Enter on a result to download it. The Format box (Alt+T) decides
whether Enter gets video (MP4) or audio only (MPEG-4, saved as an .m4a file).
You can also press Ctrl+Shift+V for video or Ctrl+Shift+A for audio
without changing the Format box.

When an audio download finishes, you are asked whether to convert it to MP3.
Press Y for yes or N for no. The original MPEG-4 file is kept either way, and
the MP3 is saved beside it. If you queue several audio downloads, you are
asked once, after the last one finishes.

While a download runs, progress is spoken at 25, 50 and 75 percent, and
"Download complete" is spoken at the end. Press F2 at any time to hear the
current status. You can keep searching and queue more downloads while one
is running.

You can also paste a YouTube link, or a playlist link, into the search box
and press Enter.

Downloads are saved in Downloads\YouTube by default. Change it with Ctrl+O.


Keyboard shortcuts
------------------
Ctrl+L or Alt+S   Search box
Alt+R             Results list
Enter             Search (in search box) or download (in results list)
Ctrl+Shift+V      Download selected as video
Ctrl+Shift+A      Download selected as audio
Ctrl+C            Copy link of selected result (in results list)
Ctrl+B            Open selected result in web browser (in results list)
Applications key  Menu for the selected result
Alt+M             Load more results
Alt+T             Format box
Ctrl+O            Choose download folder
Ctrl+E            Open download folder
Escape            Cancel current download or MP3 conversion
F2                Speak current status
Ctrl+P            Turn spoken progress on or off
Alt+G             Activity log (written history of what happened)
F1                Keyboard help


If something goes wrong
-----------------------
Downloads failing or searches returning errors usually mean YouTube changed
something. Open the Help menu (Alt+P) and choose Update yt-dlp, then restart
the program.

If you don't hear progress announcements, the speech library didn't install.
Run setup.bat again, or check the status bar (JAWS: Insert+Page Down).


Please only download videos you have the right to save, such as your own
uploads, Creative Commons videos, or where the creator allows it.
