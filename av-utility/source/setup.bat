@echo off
rem One-time setup: installs the libraries the program needs.
cd /d "%~dp0"
echo Installing required libraries. This can take a few minutes.
python -m pip install --upgrade pip
python -m pip install --upgrade wxPython "yt-dlp[default]" deno
if errorlevel 1 (
  echo.
  echo Setup failed. Make sure Python is installed and was added to PATH.
  echo Get Python from python.org and tick "Add python.exe to PATH" during install.
  pause
  exit /b 1
)
echo Installing FFmpeg for HD video and MP3 conversion...
python -m pip install --upgrade imageio-ffmpeg
if errorlevel 1 echo FFmpeg could not be installed. The program will still work, but without HD video and MP3.
echo Installing speech library for JAWS and NVDA announcements...
python -m pip install --upgrade accessible_output2
if errorlevel 1 echo Speech library could not be installed. The program will still work, but without spoken progress.
echo Putting a shortcut on the desktop...
set "AVU_DIR=%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\AV Utility.lnk'); $s.TargetPath=$env:AVU_DIR+'start.bat'; $s.WorkingDirectory=$env:AVU_DIR+''; $s.WindowStyle=7; $s.Save()"
if errorlevel 1 echo The shortcut could not be made. You can still open the program with start.bat.
if not errorlevel 1 echo There is now a shortcut called AV Utility on your desktop.
echo.
echo Setup finished. Open AV Utility from the desktop, or run start.bat.
pause
