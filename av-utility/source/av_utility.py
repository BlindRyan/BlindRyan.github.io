"""
AV Utility
----------
A small, keyboard-only YouTube search and download tool built for
screen readers such as JAWS and NVDA.

It uses standard Windows controls (through wxPython) so the screen reader
reads every field, list and button normally. Speech announcements for
background events (search finished, download progress, download complete)
go through accessible_output2 when it is installed, which talks directly to
JAWS, NVDA or Windows SAPI.

Searching and downloading are done by yt-dlp.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser

if "--self-test" in sys.argv:  # write startup errors to the report
    def _report_crash(kind, error, trace):
        import traceback
        with open(sys.argv[-1], "w", encoding="utf-8") as f:
            traceback.print_exception(kind, error, trace, file=f)
        os._exit(1)

    sys.excepthook = _report_crash

import wx

import updates

if "--check-yt-dlp" in sys.argv:  # used by the updater to try a new version
    sys.exit(updates.check(sys.argv[-1]))

yt_dlp = updates.import_yt_dlp()

APP_NAME = "AV Utility"
APP_VERSION = "1.4"
MAC = sys.platform == "darwin"
RESULTS_PER_PAGE = 20

AUDIO_QUALITIES = [  # name, yt-dlp format
    ("Standard, MPEG-4, about 128 kilobits", "bestaudio[ext=m4a][abr<=140]/bestaudio[ext=m4a]/bestaudio"),
    ("Highest bit rate YouTube has, usually Opus, up to about 160 kilobits", "bestaudio"),
    ("Smallest file, MPEG-4, about 48 kilobits", "bestaudio[ext=m4a][abr<80]/bestaudio[ext=m4a]/bestaudio"),
]
VIDEO_QUALITIES = [  # name, tallest picture
    ("Best available", 100000),
    ("Up to 1080p, full HD", 1080),
    ("Up to 720p, HD", 720),
    ("Up to 480p, smaller file", 480),
    ("Up to 360p, smallest file", 360),
]
MP3_RATES = [128, 192, 256, 320]
MP3_NOTES = {128: ", smallest file", 192: ", good for most music", 320: ", largest file"}


def video_format(height, ffmpeg):
    if not ffmpeg:  # picture and sound can't be joined, so take a ready-made file
        return f"b[ext=mp4][height<={height}]/b[height<={height}]/b[ext=mp4]/b"
    h = f"[height<={height}]"
    return f"bv*[ext=mp4]{h}+ba[ext=m4a]/b[ext=mp4]{h}/bv*{h}+ba/b{h}/b"

# --------------------------------------------------------------------------
# Speech output (optional). Talks straight to JAWS / NVDA on Windows, and to
# VoiceOver on a Mac.
# --------------------------------------------------------------------------
try:
    if MAC:
        import mac_support

        _speaker = mac_support.Speaker()
    else:
        from accessible_output2.outputs.auto import Auto as _Auto

        _speaker = _Auto()
except Exception:  # library missing or no screen reader driver
    _speaker = None


def speak(text, interrupt=False):
    if _speaker is None or not text:
        return
    try:
        _speaker.output(text, interrupt=interrupt)
    except Exception:
        pass


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def settings_path():
    path = os.path.join(updates.data_folder(), "settings.json")
    # Bring over settings from when this was Simple Accessible YouTube Downloader.
    old = os.path.join(os.environ.get("APPDATA", ""), "SimpleAYD", "settings.json")
    if not MAC and not os.path.exists(path) and os.path.exists(old):
        try:
            shutil.copyfile(old, path)
        except OSError:
            pass
    return path


DEFAULT_SETTINGS = {
    "download_folder": os.path.join(os.path.expanduser("~"), "Downloads", "YouTube"),
    "format": 0,  # 0 = video, 1 = audio
    "announce_progress": True,  # Windows
    "speak_progress_mac": False,
    "audio_quality": None,  # last choices, marked "last used" in the lists
    "video_quality": None,
    "mp3_rate": None,
}
PROGRESS_KEY = "speak_progress_mac" if MAC else "announce_progress"


def load_settings():
    settings = dict(DEFAULT_SETTINGS)
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            settings.update(json.load(f))
    except Exception:
        pass
    return settings


def save_settings(settings):
    try:
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except Exception:
        pass


def find_ffmpeg():
    """FFmpeg is needed to join HD video with audio and to make MP3 files."""
    for name in ("ffmpeg.exe", "ffmpeg"):
        local = os.path.join(app_dir(), name)
        if os.path.isfile(local):
            return local
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:  # the copy that setup.bat installs
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def free_mp3_path(audio_path):
    """An .mp3 name next to the audio file that doesn't overwrite anything."""
    base = os.path.splitext(audio_path)[0]
    path = base + ".mp3"
    n = 2
    while os.path.exists(path):
        path = f"{base} ({n}).mp3"
        n += 1
    return path


# --------------------------------------------------------------------------
# Helpers that turn data into text that reads well with a screen reader
# --------------------------------------------------------------------------
def spoken_duration(seconds):
    if not seconds:
        return "length unknown"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    if s and not h:
        parts.append(f"{s} second" + ("s" if s != 1 else ""))
    return " ".join(parts) or "0 seconds"


def spoken_views(count):
    if not count:
        return ""
    if count >= 1_000_000_000:
        return f"{count / 1_000_000_000:.1f} billion views"
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f} million views"
    if count >= 1_000:
        return f"{count / 1_000:.0f} thousand views"
    return f"{count} views"


def looks_like_url(text):
    return bool(re.match(r"^(https?://|www\.|youtu\.be/|youtube\.com/)", text.strip(), re.I))


def entry_to_result(entry):
    vid = entry.get("id")
    url = entry.get("webpage_url") or entry.get("url")
    if not url or not url.startswith("http"):
        url = f"https://www.youtube.com/watch?v={vid}"
    live = entry.get("live_status") in ("is_live", "is_upcoming")
    return {
        "title": entry.get("title") or "Untitled",
        "channel": entry.get("channel") or entry.get("uploader") or "unknown channel",
        "duration": entry.get("duration"),
        "views": entry.get("view_count"),
        "live": live,
        "url": url,
    }


def result_label(r):
    parts = [r["title"], f"by {r['channel']}"]
    parts.append("live stream" if r["live"] else spoken_duration(r["duration"]))
    views = spoken_views(r["views"])
    if views:
        parts.append(views)
    return ", ".join(parts)


class DownloadCancelled(Exception):
    pass


def show_in_folder(path):
    """Open the folder in Finder or File Explorer, with the file selected."""
    if MAC:
        subprocess.Popen(["open", "-R", path])
    elif sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')


def key(windows, mac):
    """Menu shortcut for this computer. "Ctrl" is shown as Command on a Mac."""
    return "\t" + (mac if MAC else windows)


def name_control(control, text):
    """VoiceOver doesn't use the text beside a control, so name it directly."""
    if MAC:
        mac_support.label(control, text)


def base_options():
    opts = {"quiet": True, "no_warnings": True}
    deno = updates.find_deno()
    if deno:
        opts["js_runtimes"] = {"deno": {"path": deno}}
    return opts


# --------------------------------------------------------------------------
# Keyboard help dialog: plain read-only text the screen reader can arrow through
# --------------------------------------------------------------------------
HELP_TEXT = """Keyboard shortcuts

Ctrl+L or Alt+S: Go to the search box.
Enter in the search box: Search YouTube. You can also paste a YouTube link or playlist link and press Enter.
Alt+R: Go to the results list.
Enter on a result: Download it in the format chosen in the Format box. You then choose the quality.
Ctrl+Shift+V on a result: Download it as video.
Ctrl+Shift+A on a result: Download it as audio.
When audio finishes you are asked whether to also make an MP3, and at which bit rate. The folder opens when the MP3 is saved.
Ctrl+C on a result: Copy its link.
Ctrl+B on a result: Open it in your web browser.
Applications key or Shift+F10 on a result: Menu with all of these actions.
Alt+M: Load more results.
Alt+T: Go to the Format box (video or audio).
Ctrl+O: Choose download folder.
Ctrl+E: Open the download folder in File Explorer.
Escape: Cancel the current download or MP3 conversion.
F2: Speak the current status and download progress.
Ctrl+P: Turn spoken progress updates on or off.
F1: This help.
Alt+F4: Exit.

Menus: Alt+F opens the File menu, Alt+A the Actions menu, Alt+P the Help menu.
If downloads start failing, use Help, Update yt-dlp. YouTube changes often and the update usually fixes it.

Downloads go into a queue, so you can choose several videos and they will download one after another.
If several are audio, the MP3 question comes once, after the last download.
The Activity log (Alt+G) keeps a written record of everything that happened.
"""

MAC_HELP_TEXT = """Keyboard shortcuts

Command+L: Go to the search box.
Return in the search box: Search YouTube. You can also paste a YouTube link or playlist link and press Return.
Command+R: Go to the results list.
Return on a result: Download it in the format chosen in the Format menu button. You then choose the quality.
Command+Shift+V on a result: Download it as video.
Command+Shift+A on a result: Download it as audio.
When it finishes you are asked whether to also make an MP3, and at which bit rate. The folder opens when the MP3 is saved.
Command+C on a result: Copy its link.
Command+B on a result: Open it in your web browser.
VO+Shift+M on a result: Menu with all of these actions.
Command+Shift+M: Load more results.
Command+T: Go to the Format menu button (video or audio).
Command+O: Choose download folder.
Command+E: Open the download folder in Finder.
Command+Period: Cancel the current download or MP3 conversion.
Command+I: Speak the current status and download progress.
Command+P: Turn spoken progress updates on or off. They are off to begin with.
Command+G: Go to the activity log.
Command+Slash: This help.
Command+Q: Quit.

If downloads start failing, open the Help menu and choose Update yt-dlp. YouTube changes often and the update usually fixes it.

Downloads go into a queue, so you can choose several videos and they will download one after another.
If several are audio, the MP3 question comes once, after the last download.
The activity log keeps a written record of everything that happened.
"""


class HelpDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Keyboard shortcuts", size=(560, 480))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="Help text:"), 0, wx.LEFT | wx.TOP, 8)
        text = wx.TextCtrl(self, value=MAC_HELP_TEXT if MAC else HELP_TEXT,
                           style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        sizer.Add(text, 1, wx.EXPAND | wx.ALL, 8)
        close = wx.Button(self, wx.ID_CANCEL, "&Close")
        sizer.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        name_control(text, "Keyboard shortcuts")
        text.SetFocus()
        text.SetInsertionPoint(0)


class ChoiceDialog(wx.Dialog):
    """A question with a list of answers. Return chooses, Escape closes."""

    def __init__(self, parent, title, question, choices, selected):
        super().__init__(parent, title=title)
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(self, label=question.replace("&", "&&"))
        label.Wrap(460)
        sizer.Add(label, 0, wx.ALL, 12)
        self.list = wx.ListBox(self, choices=choices, style=wx.LB_SINGLE, size=(480, 130))
        self.list.SetSelection(selected)
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        sizer.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 12)
        self.SetSizerAndFit(sizer)
        self.CentreOnParent()
        name_control(self.list, question)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.EndModal(wx.ID_OK))
        self.list.SetFocus()


class ProgressWindow(wx.Dialog):
    """Shows how far a download or MP3 conversion has got."""

    def __init__(self, parent, on_cancel, on_hide):
        super().__init__(parent, title="Working")
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.what = wx.StaticText(self, label="", size=(460, -1), style=wx.ST_ELLIPSIZE_END)
        self.gauge = wx.Gauge(self, range=100, size=(460, 24))
        self.detail = wx.StaticText(self, label="", size=(460, -1))
        for control in (self.what, self.gauge, self.detail):
            sizer.Add(control, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        hide = wx.Button(self, label="&Keep searching")
        cancel = wx.Button(self, wx.ID_CANCEL, "&Cancel")
        row.Add(hide, 0, wx.RIGHT, 12)
        row.Add(cancel, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 12)
        self.SetSizerAndFit(sizer)
        self.CentreOnParent()
        name_control(self.gauge, "Progress")
        hide.Bind(wx.EVT_BUTTON, lambda e: on_hide())
        cancel.Bind(wx.EVT_BUTTON, lambda e: on_cancel())
        self.Bind(wx.EVT_CLOSE, lambda e: on_hide())
        hide.SetFocus()

    def show(self, heading, title, percent, detail):
        if self.GetTitle() != heading:
            self.SetTitle(heading)
        if self.what.GetLabelText() != title:
            self.what.SetLabelText(title)
        if percent is None:
            self.gauge.Pulse()
        else:
            self.gauge.SetValue(percent)
        if self.detail.GetLabelText() != detail:
            self.detail.SetLabelText(detail)


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------
class MainFrame(wx.Frame):
    def __init__(self):
        super().__init__(None, title=APP_NAME, size=(760, 620))
        self.settings = load_settings()
        self.ffmpeg = find_ffmpeg()
        self.results = []
        self.last_query = ""
        self.searching = False

        self.queue = []
        self.queue_lock = threading.Lock()
        self.downloading = False  # True while downloading or converting
        self.modal_open = False
        self.convert_thread = None
        self.progress_window = None
        self.progress_heading = ("", "")
        self.mp3_candidates = []  # finished audio files to ask about
        self.cancel_flag = threading.Event()
        self.status_text = "Ready."
        self.last_spoken_percent = -1

        self._build_menu()
        self._build_ui()
        self.CreateStatusBar()
        self.set_status("Ready. Type what you want to find and press Enter.")

        if not self.ffmpeg:
            self.log("FFmpeg was not found. Videos will download in a single file "
                     "of up to 720p, and audio can't be converted to MP3. "
                     "Install AV Utility again to fix this.")
        if _speaker is None:
            self.log("Speech library not found. Progress messages will appear in "
                     "the status bar and activity log only.")

        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Centre()
        self.search_box.SetFocus()

    # ---------------- layout ----------------
    def _build_ui(self):
        p = wx.Panel(self)
        main = wx.BoxSizer(wx.VERTICAL)

        # Each label is created immediately before its control. Windows screen
        # readers use that order to find the control's name.
        row = wx.BoxSizer(wx.HORIZONTAL)
        lbl = wx.StaticText(p, label="&Search YouTube or paste a link:")
        self.search_box = wx.TextCtrl(p, style=wx.TE_PROCESS_ENTER)
        self.search_btn = wx.Button(p, label="Search")
        row.Add(lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row.Add(self.search_box, 1, wx.EXPAND | wx.RIGHT, 6)
        row.Add(self.search_btn, 0)
        main.Add(row, 0, wx.EXPAND | wx.ALL, 8)

        main.Add(wx.StaticText(p, label="Search &results:"), 0, wx.LEFT | wx.RIGHT, 8)
        self.results_list = wx.ListBox(p, style=wx.LB_SINGLE)
        main.Add(self.results_list, 1, wx.EXPAND | wx.ALL, 8)

        row2 = wx.BoxSizer(wx.HORIZONTAL)
        self.more_btn = wx.Button(p, label="Load &more results")
        self.more_btn.Disable()
        fmt_lbl = wx.StaticText(p, label="Forma&t:")
        self.format_choice = wx.Choice(p, choices=["Video (MP4)", "Audio only"])
        self.format_choice.SetSelection(self.settings.get("format", 0))
        self.download_btn = wx.Button(p, label="&Download selected")
        row2.Add(self.more_btn, 0, wx.RIGHT, 12)
        row2.Add(fmt_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row2.Add(self.format_choice, 0, wx.RIGHT, 12)
        row2.Add(self.download_btn, 0)
        main.Add(row2, 0, wx.LEFT | wx.RIGHT, 8)

        row3 = wx.BoxSizer(wx.HORIZONTAL)
        folder_lbl = wx.StaticText(p, label="Download f&older:")
        self.folder_box = wx.TextCtrl(p, value=self.settings["download_folder"],
                                      style=wx.TE_READONLY)
        self.browse_btn = wx.Button(p, label="&Browse...")
        self.open_btn = wx.Button(p, label="Op&en folder")
        row3.Add(folder_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row3.Add(self.folder_box, 1, wx.EXPAND | wx.RIGHT, 6)
        row3.Add(self.browse_btn, 0, wx.RIGHT, 6)
        row3.Add(self.open_btn, 0)
        main.Add(row3, 0, wx.EXPAND | wx.ALL, 8)

        row4 = wx.BoxSizer(wx.HORIZONTAL)
        gauge_lbl = wx.StaticText(p, label="Download progress:")
        self.gauge = wx.Gauge(p, range=100)
        self.cancel_btn = wx.Button(p, label="&Cancel download")
        self.cancel_btn.Disable()
        row4.Add(gauge_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row4.Add(self.gauge, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row4.Add(self.cancel_btn, 0)
        main.Add(row4, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        main.Add(wx.StaticText(p, label="Activity lo&g:"), 0, wx.LEFT | wx.TOP, 8)
        self.log_box = wx.TextCtrl(p, size=(-1, 110),
                                   style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        main.Add(self.log_box, 0, wx.EXPAND | wx.ALL, 8)

        p.SetSizer(main)

        for control, text in ((self.search_box, "Search YouTube or paste a link"),
                              (self.results_list, "Search results"),
                              (self.format_choice, "Format"),
                              (self.folder_box, "Download folder"),
                              (self.gauge, "Download progress"),
                              (self.log_box, "Activity log")):
            name_control(control, text)

        # events
        self.search_box.Bind(wx.EVT_TEXT_ENTER, self.on_search)
        self.search_btn.Bind(wx.EVT_BUTTON, self.on_search)
        self.more_btn.Bind(wx.EVT_BUTTON, self.on_more)
        self.download_btn.Bind(wx.EVT_BUTTON, lambda e: self.download_selected())
        self.browse_btn.Bind(wx.EVT_BUTTON, self.on_choose_folder)
        self.open_btn.Bind(wx.EVT_BUTTON, self.on_open_folder)
        self.cancel_btn.Bind(wx.EVT_BUTTON, self.on_cancel)
        self.format_choice.Bind(wx.EVT_CHOICE, self.on_format_change)
        self.results_list.Bind(wx.EVT_CHAR_HOOK, self.on_list_key)
        self.results_list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.download_selected())
        self.results_list.Bind(wx.EVT_CONTEXT_MENU, self.on_list_menu)

    def _build_menu(self):
        mb = wx.MenuBar()

        file_menu = wx.Menu()
        m_folder = file_menu.Append(wx.ID_ANY, "&Choose download folder...\tCtrl+O")
        m_open = file_menu.Append(wx.ID_ANY, "&Open download folder\tCtrl+E")
        file_menu.AppendSeparator()
        m_exit = file_menu.Append(wx.ID_EXIT, "E&xit" + key("Alt+F4", "Ctrl+Q"))
        mb.Append(file_menu, "&File")

        if MAC:  # Mac apps need an Edit menu for copy and paste to work
            edit_menu = wx.Menu()
            for text, action in (("Cut\tCtrl+X", "Cut"), ("Copy\tCtrl+C", "Copy"),
                                 ("Paste\tCtrl+V", "Paste"),
                                 ("Select All\tCtrl+A", "SelectAll")):
                self.Bind(wx.EVT_MENU, lambda e, a=action: self.on_edit(a),
                          edit_menu.Append(wx.ID_ANY, text))
            mb.Append(edit_menu, "Edit")

        dl_menu = wx.Menu()
        m_find = dl_menu.Append(wx.ID_ANY, "Go to &search box\tCtrl+L")
        if MAC:  # Windows reaches these with Alt and the underlined letter
            for text, handler in (
                    ("Go to results list\tCtrl+R", lambda e: self.results_list.SetFocus()),
                    ("Go to Format\tCtrl+T", lambda e: self.format_choice.SetFocus()),
                    ("Go to activity log\tCtrl+G", lambda e: self.log_box.SetFocus()),
                    ("Load more results\tCtrl+Shift+M", self.on_more)):
                self.Bind(wx.EVT_MENU, handler, dl_menu.Append(wx.ID_ANY, text))
        dl_menu.AppendSeparator()
        m_dl = dl_menu.Append(wx.ID_ANY, "&Download selected\tCtrl+D")
        m_dlv = dl_menu.Append(wx.ID_ANY, "Download as &video\tCtrl+Shift+V")
        m_dla = dl_menu.Append(wx.ID_ANY, "Download as &audio\tCtrl+Shift+A")
        m_cancel = dl_menu.Append(wx.ID_ANY, "&Cancel current download" + key("Escape", "Ctrl+."))
        dl_menu.AppendSeparator()
        self.m_announce = dl_menu.AppendCheckItem(wx.ID_ANY, "Speak &progress updates\tCtrl+P")
        self.m_announce.Check(self.settings.get(PROGRESS_KEY, not MAC))
        m_status = dl_menu.Append(wx.ID_ANY, "Speak current &status" + key("F2", "Ctrl+I"))
        mb.Append(dl_menu, "&Actions")


        help_menu = wx.Menu()
        m_help = help_menu.Append(wx.ID_HELP, "&Keyboard shortcuts" + key("F1", "Ctrl+/"))
        m_update = help_menu.Append(wx.ID_ANY, "&Update yt-dlp (fixes most download errors)")
        m_about = help_menu.Append(wx.ID_ABOUT, "&About")
        mb.Append(help_menu, "Hel&p")

        self.SetMenuBar(mb)

        b = self.Bind
        b(wx.EVT_MENU, self.on_choose_folder, m_folder)
        b(wx.EVT_MENU, self.on_open_folder, m_open)
        b(wx.EVT_MENU, lambda e: self.Close(), m_exit)
        b(wx.EVT_MENU, lambda e: self.download_selected(), m_dl)
        b(wx.EVT_MENU, lambda e: self.download_selected(audio=False), m_dlv)
        b(wx.EVT_MENU, lambda e: self.download_selected(audio=True), m_dla)
        b(wx.EVT_MENU, self.on_cancel, m_cancel)
        b(wx.EVT_MENU, self.on_toggle_announce, self.m_announce)
        b(wx.EVT_MENU, self.on_speak_status, m_status)
        b(wx.EVT_MENU, lambda e: self.focus_search(), m_find)
        b(wx.EVT_MENU, self.on_help, m_help)
        b(wx.EVT_MENU, self.on_update_ytdlp, m_update)
        b(wx.EVT_MENU, self.on_about, m_about)

    def on_edit(self, action):
        focus = wx.Window.FindFocus()
        if isinstance(focus, wx.TextCtrl):
            getattr(focus, action)()
        elif action == "Copy":
            self.copy_link()

    # ---------------- small utilities ----------------
    def set_status(self, text):
        self.status_text = text
        self.SetStatusText(text)

    def log(self, text):
        self.log_box.AppendText(text + "\n")

    def announce(self, text, interrupt=False):
        """Show the message everywhere and speak it."""
        self.set_status(text)
        self.log(text)
        speak(text, interrupt)

    def focus_search(self):
        self.search_box.SetFocus()
        self.search_box.SelectAll()

    def selected_result(self):
        i = self.results_list.GetSelection()
        if i == wx.NOT_FOUND or i >= len(self.results):
            return None
        return self.results[i]

    # ---------------- search ----------------
    def on_search(self, event=None):
        query = self.search_box.GetValue().strip()
        if not query:
            speak("Type something to search for first.", True)
            return
        if self.searching:
            speak("Still searching, please wait.", True)
            return
        self.last_query = query
        self.results = []
        self.results_list.Clear()
        self.more_btn.Disable()
        self.start_search(query, RESULTS_PER_PAGE, append=False)

    def on_more(self, event=None):
        if not self.last_query or self.searching or looks_like_url(self.last_query):
            return
        self.start_search(self.last_query, len(self.results) + RESULTS_PER_PAGE, append=True)

    def start_search(self, query, count, append):
        self.searching = True
        if looks_like_url(query):
            self.announce("Getting video information...", True)
        else:
            self.announce(f"Searching for {query}...", True)
        threading.Thread(target=self._search_worker,
                         args=(query, count, append), daemon=True).start()

    def _search_worker(self, query, count, append):
        opts = {**base_options(), "extract_flat": "in_playlist", "skip_download": True}
        target = query if looks_like_url(query) else f"ytsearch{count}:{query}"
        if looks_like_url(query) and not query.lower().startswith("http"):
            target = "https://" + query
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target, download=False)
            entries = info.get("entries") if "entries" in info else [info]
            found = [entry_to_result(e) for e in (entries or []) if e]
            wx.CallAfter(self._search_done, found, append)
        except Exception as e:
            wx.CallAfter(self._search_failed, str(e))

    def _search_done(self, found, append):
        self.searching = False
        if append:
            new = found[len(self.results):]
            start = len(self.results)
        else:
            new = found
            start = 0
        if not new:
            self.announce("No more results." if append else "No results found.", True)
            return
        self.results.extend(new)
        self.results_list.Append([result_label(r) for r in new])
        self.more_btn.Enable(not looks_like_url(self.last_query))
        if append:
            self.announce(f"{len(new)} more results loaded.", True)
        else:
            self.announce(f"{len(new)} results.", True)
        self.results_list.SetSelection(start)
        self.results_list.SetFocus()

    def _search_failed(self, message):
        self.searching = False
        self.announce("Search failed. " + clean_error(message), True)

    # ---------------- results list keys ----------------
    def on_list_key(self, event):
        key = event.GetKeyCode()
        ctrl = event.ControlDown()
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.download_selected()
        elif ctrl and key == ord("C"):
            self.copy_link()
        elif ctrl and key == ord("B"):
            self.open_in_browser()
        else:
            event.Skip()

    def on_list_menu(self, event):
        if self.selected_result() is None:
            return
        menu = wx.Menu()
        items = [
            ("Download as &video", lambda e: self.download_selected(audio=False)),
            ("Download as &audio", lambda e: self.download_selected(audio=True)),
            ("&Copy link\tCtrl+C", lambda e: self.copy_link()),
            ("Open in web &browser\tCtrl+B", lambda e: self.open_in_browser()),
        ]
        for label, handler in items:
            item = menu.Append(wx.ID_ANY, label)
            self.Bind(wx.EVT_MENU, handler, item)
        self.results_list.PopupMenu(menu)
        menu.Destroy()

    def copy_link(self):
        r = self.selected_result()
        if not r:
            return
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject(r["url"]))
            wx.TheClipboard.Close()
            speak("Link copied.", True)

    def open_in_browser(self):
        r = self.selected_result()
        if r:
            webbrowser.open(r["url"])

    # ---------------- download queue ----------------
    def download_selected(self, audio=None):
        r = self.selected_result()
        if r is None:
            speak("Select a video in the results list first.", True)
            return
        if r["live"]:
            speak("Live streams can't be downloaded with this program.", True)
            return
        if audio is None:
            audio = self.format_choice.GetSelection() == 1
        fmt = self.choose_quality(audio)
        if fmt is None:
            return
        with self.queue_lock:
            self.queue.append((r, audio, fmt))
            waiting = len(self.queue)
        kind = "audio" if audio else "video"
        if self.downloading:
            self.announce(f"Added to queue as {kind}: {r['title']}. "
                          f"{waiting} waiting.", True)
        else:
            self.start_next_download()

    def start_next_download(self):
        with self.queue_lock:
            if not self.queue:
                self.downloading = False
                self.cancel_btn.Disable()
                return
            r, audio, fmt = self.queue.pop(0)
        folder = self.settings["download_folder"]
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self.announce(f"Can't use the download folder: {e}", True)
            self.downloading = False
            return
        self.downloading = True
        self.cancel_flag.clear()
        self.cancel_btn.Enable()
        self.gauge.SetValue(0)
        self.last_spoken_percent = -1
        kind = "audio" if audio else "video"
        self.announce(f"Downloading {kind}: {r['title']}", True)
        self.open_progress(f"Downloading {kind}", r["title"], "Contacting YouTube. This can take a few seconds.")
        threading.Thread(target=self._download_worker,
                         args=(r, audio, fmt, folder), daemon=True).start()

    def choose(self, title, question, choices, last, default=0):
        """Ask with a list. Returns the number chosen, or None."""
        names = [n + (" (last used)" if i == last else "") for i, n in enumerate(choices)]
        dlg = ChoiceDialog(self, title, question, names, default if last is None else last)
        self.modal_open = True
        try:
            return dlg.list.GetSelection() if dlg.ShowModal() == wx.ID_OK else None
        finally:
            self.modal_open = False
            dlg.Destroy()

    def last_choice(self, key, choices):
        last = self.settings.get(key)
        return last if isinstance(last, int) and 0 <= last < len(choices) else None

    def choose_quality(self, audio):
        """Returns the yt-dlp format to use, or None if the person changed their mind."""
        key, options = (("audio_quality", AUDIO_QUALITIES) if audio
                        else ("video_quality", VIDEO_QUALITIES))
        title = "Audio quality" if audio else "Video quality"
        i = self.choose(title, f"Choose the {title.lower()}:", [n for n, _ in options],
                        self.last_choice(key, options))
        if i is None:
            return None
        self.settings[key] = i
        save_settings(self.settings)
        return options[i][1] if audio else video_format(options[i][1], self.ffmpeg)

    # ---------------- progress window ----------------
    def open_progress(self, heading, title, detail):
        self.progress_heading = (heading, title)
        if self.progress_window is None:
            self.progress_window = ProgressWindow(self, self.on_cancel, self.close_progress)
            self.progress_window.show(heading, title, None, detail)
            self.progress_window.Show()
        else:
            self.progress_window.show(heading, title, None, detail)

    def close_progress(self):
        if self.progress_window:
            self.progress_window.Destroy()
            self.progress_window = None
            self.Raise()
            self.results_list.SetFocus()

    def _download_worker(self, r, audio, fmt, folder):
        parts = []  # a video usually comes in two parts, picture then sound

        def progress_hook(d):
            if self.cancel_flag.is_set():
                raise DownloadCancelled()
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                done = d.get("downloaded_bytes") or 0
                name = d.get("filename")
                if name not in parts:
                    parts.append(name)
                if total:
                    percent = done * 100 / total
                    if not audio:  # one count that only goes up
                        percent = percent * 0.9 if len(parts) == 1 else 90 + percent / 10
                    wx.CallAfter(self._progress, int(percent), d.get("eta"))

        def pp_hook(d):
            if d.get("status") == "started" and d.get("postprocessor") in (
                    "ExtractAudio", "Merger", "FFmpegExtractAudio", "FFmpegMerger"):
                wx.CallAfter(self.announce, "Processing file, almost done...")

        opts = {
            **base_options(),
            "outtmpl": os.path.join(folder, "%(title)s.%(ext)s"),
            "windowsfilenames": True,
            "noplaylist": True,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [pp_hook],
        }
        if self.ffmpeg:
            opts["ffmpeg_location"] = self.ffmpeg
        if audio:
            opts["format"] = fmt  # MP3 is offered after the download
        else:
            opts["format"] = fmt
            if self.ffmpeg:
                opts["merge_output_format"] = "mp4"

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(r["url"], download=True)
            path = None
            if audio:
                files = (info or {}).get("requested_downloads") or []
                path = files[0].get("filepath") if files else None
                if path and path.endswith(".webm") and self.ffmpeg:
                    path = self._opus_file(path)
            wx.CallAfter(self._download_done, r, None, path, (info or {}).get("duration"))
        except Exception as e:
            if self.cancel_flag.is_set():
                wx.CallAfter(self._download_done, r, "cancelled")
            else:
                wx.CallAfter(self._download_done, r, clean_error(str(e)))

    def _opus_file(self, path):
        """Put Opus audio in a file that music players recognise. The sound isn't changed."""
        target = os.path.splitext(path)[0] + ".opus"
        subprocess.run([self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                        "-i", path, "-vn", "-c:a", "copy", target],
                       check=True, stdin=subprocess.DEVNULL, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        os.remove(path)
        return target

    def _progress(self, percent, seconds_left=None, doing="Downloading"):
        if not self.downloading:
            return
        percent = max(0, min(100, percent))
        self.gauge.SetValue(percent)
        text = f"{percent} percent"
        if seconds_left:
            text += f", about {spoken_duration(seconds_left)} left"
        self.set_status(f"{doing}: {text}")
        if self.progress_window:
            self.progress_window.show(*self.progress_heading, percent, text)
        # Speak at every 25 percent so the screen reader isn't flooded.
        step = (percent // 25) * 25
        if self.m_announce.IsChecked() and step != self.last_spoken_percent and 0 < step < 100:
            self.last_spoken_percent = step
            speak(f"{step} percent")

    def _download_done(self, r, error, audio_path=None, duration=None):
        if error == "cancelled":
            self.announce(f"Download cancelled: {r['title']}", True)
        elif error:
            self.announce(f"Download failed: {r['title']}. {error}", True)
        else:
            self.gauge.SetValue(100)
            self.announce(f"Download complete: {r['title']}", True)
            wx.Bell()
            if audio_path and os.path.isfile(audio_path):
                self.mp3_candidates.append((r["title"], audio_path, duration))
        self.downloading = False
        with self.queue_lock:
            remaining = len(self.queue)
        if remaining:
            self.start_next_download()
        else:
            self.cancel_btn.Disable()
            self.close_progress()
            self.ask_about_mp3()

    # ---------------- MP3 conversion ----------------
    def ask_about_mp3(self):
        """Offer MP3 copies of the audio files that just finished."""
        if not self or not self.mp3_candidates or self.downloading:
            return  # still downloading: asked again when the queue is empty
        if self.searching or self.modal_open:
            wx.CallLater(500, self.ask_about_mp3)
            return
        files, self.mp3_candidates = self.mp3_candidates, []
        if not self.ffmpeg:
            self.announce("Audio saved. It can't be converted to MP3 because "
                          "FFmpeg is missing. Install AV Utility again to fix this.")
            return
        if len(files) == 1:
            question = f"{files[0][0]} is saved. Convert it to MP3?"
        else:
            question = f"{len(files)} audio files are saved. Convert them all to MP3?"
        if not self.IsActive():
            speak("Audio downloaded. Switch to AV Utility to choose "
                  "whether to convert it to MP3.")
            self.RequestUserAttention()
        choices = [f"Yes, {n} kilobits{MP3_NOTES.get(n, '')}" for n in MP3_RATES]
        i = self.choose("Convert to MP3?", question, choices + ["No, keep the original only"],
                        self.last_choice("mp3_rate", MP3_RATES), MP3_RATES.index(192))
        if i is None or i >= len(MP3_RATES):
            self.announce("Kept the original audio.", True)
            return
        self.settings["mp3_rate"] = i
        save_settings(self.settings)
        self.start_conversion(files, MP3_RATES[i])

    def start_conversion(self, files, rate=192):
        self.downloading = True
        self.cancel_flag.clear()
        self.cancel_btn.Enable()
        self.gauge.SetValue(0)
        self.last_spoken_percent = -1
        self.announce("Converting to MP3...", True)
        self.open_progress(f"Converting to MP3, {rate} kilobits", files[0][0], "")
        self.convert_thread = threading.Thread(target=self._convert_worker,
                                               args=(files, rate), daemon=True)
        self.convert_thread.start()

    def _convert_worker(self, files, rate):
        made, failed = [], []
        for i, (title, path, duration) in enumerate(files):
            if self.cancel_flag.is_set():
                break

            def progress(percent, i=i):
                wx.CallAfter(self._progress, (i * 100 + percent) // len(files), None, "Converting")

            try:
                target = self._convert_one(path, rate, duration, progress)
                if target:
                    made.append(target)
            except Exception as e:
                failed.append((title, str(e)))
        wx.CallAfter(self._convert_done, made, failed, self.cancel_flag.is_set())

    def _convert_one(self, path, rate=192, duration=None, progress=None):
        """Convert one file. Returns the MP3 path, or None if cancelled."""
        target = free_mp3_path(path)
        temp = target + ".part"
        proc = subprocess.Popen(
            [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
             "-progress", "pipe:1", "-i", path, "-vn", "-c:a", "libmp3lame",
             "-b:a", f"{rate}k", "-f", "mp3", temp],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            message = ""
            for line in proc.stdout:  # FFmpeg reports about twice a second
                if self.cancel_flag.is_set():
                    proc.kill()
                    proc.wait()
                    return None
                name, _, value = line.strip().partition("=")
                if name == "out_time_us" and value.isdigit() and duration and progress:
                    progress(min(100, int(int(value) / 10000 / duration)))
                elif not re.fullmatch(r"\w+=.*", line.strip()) and line.strip():
                    message = line.strip()
            if proc.wait() != 0:
                raise RuntimeError(message[:200] or "FFmpeg stopped with an error.")
            os.replace(temp, target)
            return target
        finally:
            if os.path.exists(temp):
                try:
                    os.remove(temp)
                except OSError:
                    pass

    def _convert_done(self, made, failed, cancelled):
        for title, error in failed:
            self.log(f"Could not convert {title}: {error}")
        for path in made:
            self.log(f"Saved {path}")
        if cancelled:
            text = "MP3 conversion cancelled. The original audio is still saved."
        elif failed and len(failed) == 1 and not made:
            text = f"MP3 conversion failed. {failed[0][1]} The original audio is still saved."
        elif failed:
            text = (f"{len(made)} converted to MP3, {len(failed)} failed. "
                    "Details are in the activity log.")
        elif len(made) == 1:
            text = f"MP3 saved: {os.path.basename(made[0])}. Opening the folder."
        else:
            text = f"{len(made)} MP3 files saved. Opening the folder."
        self.announce(text, True)
        self.close_progress()
        if made:
            wx.Bell()
        self.downloading = False
        self.start_next_download()  # anything queued while converting
        if made and not cancelled and not self.downloading:
            # Leave time to hear that it's saved before the folder comes up.
            wx.CallLater(2000, show_in_folder, made[-1])
        self.ask_about_mp3()

    def run_modal(self, dlg):
        """Show a dialog, and hold the MP3 question back while it is open."""
        self.modal_open = True
        try:
            return dlg.ShowModal()
        finally:
            self.modal_open = False
            dlg.Destroy()

    def on_cancel(self, event=None):
        if self.downloading:
            self.cancel_flag.set()
            speak("Cancelling...", True)
        else:
            speak("Nothing is downloading or converting.", True)

    # ---------------- settings & misc ----------------
    def on_format_change(self, event):
        self.settings["format"] = self.format_choice.GetSelection()
        save_settings(self.settings)

    def on_choose_folder(self, event=None):
        dlg = wx.DirDialog(self, "Choose where downloads are saved",
                           defaultPath=self.settings["download_folder"])
        self.modal_open = True
        answer = dlg.ShowModal()
        self.modal_open = False
        if answer == wx.ID_OK:
            path = dlg.GetPath()
            self.settings["download_folder"] = path
            self.folder_box.SetValue(path)
            save_settings(self.settings)
            self.announce(f"Downloads will be saved in {path}")
        dlg.Destroy()

    def on_open_folder(self, event=None):
        folder = self.settings["download_folder"]
        os.makedirs(folder, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    def on_toggle_announce(self, event=None):
        on = self.m_announce.IsChecked()
        self.settings[PROGRESS_KEY] = on
        save_settings(self.settings)
        speak("Progress updates on." if on else "Progress updates off.", True)

    def on_speak_status(self, event=None):
        with self.queue_lock:
            waiting = len(self.queue)
        msg = self.status_text
        if waiting:
            msg += f" {waiting} more in the queue."
        speak(msg, True)

    def on_help(self, event=None):
        self.run_modal(HelpDialog(self))

    def on_about(self, event=None):
        self.run_modal(wx.MessageDialog(
            self, f"{APP_NAME} version {APP_VERSION}.\n"
            f"Uses yt-dlp version {yt_dlp.version.__version__}.\n"
            "Press F1 in the main window for keyboard shortcuts.",
            "About", wx.OK | wx.ICON_INFORMATION))

    def on_update_ytdlp(self, event=None):
        self.announce("Updating yt-dlp, please wait...", True)

        def worker():
            try:
                if updates.FROZEN:
                    version = updates.update()
                else:
                    subprocess.run(
                        [sys.executable, "-m", "pip", "install", "--upgrade",
                         "yt-dlp[default]", "deno"],
                        check=True, capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    version = "done"
                msg = ("yt-dlp updated. Close and reopen the program to use the new version."
                       if version else "You already have the newest yt-dlp.")
            except Exception as e:
                msg = f"Update failed. Check your internet connection and try again. {e}"[:200]
            wx.CallAfter(self.announce, msg, True)

        threading.Thread(target=worker, daemon=True).start()

    def on_close(self, event):
        if self.downloading:
            dlg = wx.MessageDialog(self, "A download or conversion is still running. Exit anyway?",
                                   "Exit", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            if self.run_modal(dlg) != wx.ID_YES:
                event.Veto()
                return
            self.cancel_flag.set()
            if self.convert_thread:
                self.convert_thread.join(3)  # let it remove its unfinished file
        save_settings(self.settings)
        self.Destroy()


def clean_error(message):
    """yt-dlp errors are long and full of codes; keep the useful part."""
    message = re.sub(r"\x1b\[[0-9;]*m", "", message)
    message = message.replace("ERROR: ", "")
    message = re.sub(r"\[youtube\] [\w-]+: ", "", message)
    if "Sign in to confirm" in message:
        return "YouTube is asking to confirm you're not a bot. Try again later or update yt-dlp from the Help menu."
    if "Private video" in message:
        return "This video is private."
    if "unavailable" in message.lower():
        return "This video is not available."
    if "getaddrinfo" in message or "Unable to download webpage" in message:
        return "Could not reach YouTube. Check your internet connection."
    first = message.strip().splitlines()[0] if message.strip() else "Unknown error."
    return first[:200]


def self_test(report_path):
    """Used when building: checks that the installed app has all its parts."""
    import faulthandler
    import tempfile
    import traceback
    report = {"version": APP_VERSION}
    ok = True
    stuck = open(report_path + ".stuck", "w")
    faulthandler.dump_traceback_later(240, exit=True, file=stuck)

    def save():
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

    def step(name, action, required=True):
        nonlocal ok
        try:
            report[name] = action()
        except Exception:
            report[name] = "FAILED " + traceback.format_exc()[-700:]
            ok = ok and not required
        save()

    save()
    app = wx.App(False)
    frame = MainFrame()
    frame.Show()
    folder = tempfile.mkdtemp()
    sample = os.path.join(folder, "sample.m4a")

    def convert():
        subprocess.run([frame.ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "sine=440",
                        "-t", "2", "-c:a", "aac", sample], check=True)
        return os.path.getsize(frame._convert_one(sample)) > 10000 or 1 / 0

    def ejs():
        import yt_dlp_ejs
        import yt_dlp_ejs.yt.solver as solver
        return f"{yt_dlp_ejs.version} {len(solver.core())}"

    def labels():
        found = [str(mac_support.native(c).accessibilityLabel()) for c in (
            frame.search_box, frame.results_list, frame.format_choice, frame.folder_box,
            frame.gauge, frame.log_box)]
        assert all(found) and "None" not in found, found
        return found

    def announce():
        mac_support.Speaker()._post("Test", True)
        return True

    def online():
        with yt_dlp.YoutubeDL({**base_options(), "extract_flat": True}) as ydl:
            hit = ydl.extract_info("ytsearch1:big buck bunny", download=False)["entries"][0]
        opts = {**base_options(), "format": "bestaudio[ext=m4a]/bestaudio",
                "outtmpl": os.path.join(folder, "online.%(ext)s")}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(hit["url"], download=True)
        return [hit["title"], info["requested_downloads"][0]["ext"]]

    step("yt_dlp", lambda: [yt_dlp.version.__version__, yt_dlp.__file__])
    step("ejs", ejs)
    step("deno", lambda: subprocess.run([updates.find_deno(), "--version"], check=True,
                                        capture_output=True, text=True).stdout.split("\n")[0])
    step("mp3", convert)
    step("speech", lambda: type(_speaker).__name__ if _speaker else 1 / 0)
    if MAC:
        step("labels", labels)
        step("announce", announce)
    if "--force-update" in sys.argv:
        step("update", lambda: updates.update(force=True))
    step("online", online, required=False)
    os._exit(0 if ok else 1)


def main():
    if "--self-test" in sys.argv:
        self_test(sys.argv[-1])
    app = wx.App(False)
    app.SetAppName(APP_NAME)
    frame = MainFrame()
    frame.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
