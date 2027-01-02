"""
Song PDF Search
---------------
Keeps a collection of song PDFs in one place and finds them by title or artist.
Made for JAWS, NVDA and VoiceOver: every control is a standard, named control.
"""

import os
import subprocess
import sys
import threading

import wx

import library
import reader

APP_NAME = "Song PDF Search"
APP_VERSION = "1.1"
MAC = sys.platform == "darwin"
WILDCARD = f"Saved song library (*{library.LIBRARY_EXT})|*{library.LIBRARY_EXT}"

try:
    if MAC:
        import mac_support

        _speaker = mac_support.Speaker()
    else:
        from accessible_output2.outputs.auto import Auto as _Auto

        _speaker = _Auto()
except Exception:  # no screen reader support available
    _speaker = None


def speak(text, interrupt=False):
    if _speaker is not None and text:
        try:
            _speaker.output(text, interrupt=interrupt)
        except Exception:
            pass


def name_control(control, text):
    """VoiceOver doesn't use the text beside a control, so name it directly."""
    if MAC:
        mac_support.label(control, text)


def songs(n):
    return "1 song" if n == 1 else f"{n:,} songs"


def open_file(path):
    if MAC:
        subprocess.Popen(["open", path])
    elif sys.platform == "win32":
        os.startfile(path)


HELP_TEXT = """{C}+F: Go to the search box. Type part of a title or artist, in any order.
Down Arrow or {E} in the search box: Go to the list of songs.
{E} on a song: Read it, as plain text you can arrow through. Escape goes back to the list.
{C}+{E} on a song: Open the PDF itself in your usual PDF program.
Escape: Clear the search and show every song.
{C}+N: Add a song. Choose one or more PDF files.
{C}+Shift+N: Add every PDF in a folder. Songs you already have are skipped.
{D} on a song: Remove it from the list.
{C}+S: Save all your songs as one file, to use on another computer.
{C}+O: Load songs from a file saved that way.
{H}: This help.

If a PDF is only a picture, its text is recognised for you. That takes a few
seconds the first time, and can have mistakes, mostly in the chords.

Your songs are copied into the app, so you can move or delete the originals.
Removed songs are kept in a folder called Removed songs, beside your songs.
""".format(**({"C": "Command", "E": "Return", "D": "Command+Delete", "H": "Command+Slash"} if MAC
              else {"C": "Ctrl", "E": "Enter", "D": "Delete", "H": "F1"}))


class SongDialog(wx.Dialog):
    """Title and artist for a song that is being added."""

    def __init__(self, parent, title, artist):
        super().__init__(parent, title="Add a song")
        grid = wx.BoxSizer(wx.VERTICAL)
        self.title_box = self._field(grid, "Song &title:", title)
        self.artist_box = self._field(grid, "&Artist (you can leave this empty):", artist)
        grid.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 12)
        self.FindWindow(wx.ID_OK).SetLabel("Add song")
        self.SetSizerAndFit(grid)
        self.CentreOnParent()
        name_control(self.title_box, "Song title")
        name_control(self.artist_box, "Artist, optional")
        self.title_box.SetFocus()
        self.title_box.SelectAll()

    def _field(self, sizer, label, value):
        sizer.Add(wx.StaticText(self, label=label), 0, wx.LEFT | wx.TOP | wx.RIGHT, 12)
        box = wx.TextCtrl(self, value=value, size=(420, -1))
        sizer.Add(box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        return box


class ReaderWindow(wx.Dialog):
    """A song as plain text."""

    def __init__(self, parent, title, text, recognised):
        super().__init__(parent, title=title, size=(820, 680),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        sizer = wx.BoxSizer(wx.VERTICAL)
        # Lines aren't wrapped, so chords stay above their words.
        self.text = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP)
        self.text.SetFont(wx.Font(wx.FontInfo(13).Family(wx.FONTFAMILY_TELETYPE)))
        sizer.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        if recognised:
            sizer.Add(wx.StaticText(self, label="This text was recognised from a picture, so it may have mistakes."),
                      0, wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        pdf = wx.Button(self, label="Open the &PDF")
        pdf.Bind(wx.EVT_BUTTON, lambda e: parent.on_open_pdf())
        row.Add(pdf, 0, wx.RIGHT, 8)
        row.Add(wx.Button(self, wx.ID_CANCEL, "&Close"))
        sizer.Add(row, 0, wx.ALL, 8)
        self.SetSizer(sizer)
        self.CentreOnParent()
        name_control(self.text, title)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.text.SetInsertionPoint(0)
        self.text.SetFocus()

    def on_key(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and event.ControlDown():
            self.GetParent().on_open_pdf()
        elif event.GetKeyCode() == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_CANCEL)
        else:
            event.Skip()


class MainFrame(wx.Frame):
    def __init__(self, folder=None):
        super().__init__(None, title=APP_NAME, size=(760, 620))
        self.library = library.Library(folder or os.path.join(library.data_folder(), "Songs"))
        self.shown = []
        self.busy = False
        self.reading = False
        self.reader_window = None
        self.cancel = threading.Event()

        p = wx.Panel(self)
        main = wx.BoxSizer(wx.VERTICAL)
        main.Add(wx.StaticText(p, label="&Search by title or artist:"), 0, wx.ALL, 8)
        self.search_box = wx.TextCtrl(p, style=wx.TE_PROCESS_ENTER)
        main.Add(self.search_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        main.Add(wx.StaticText(p, label="S&ongs:"), 0, wx.ALL, 8)
        self.list = wx.ListBox(p, style=wx.LB_SINGLE)
        main.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, handler in (("&Read song", self.on_open), ("Open &PDF", self.on_open_pdf), ("Add a so&ng...", self.on_add)):
            b = wx.Button(p, label=label)
            b.Bind(wx.EVT_BUTTON, handler)
            row.Add(b, 0, wx.RIGHT, 8)
        self.cancel_btn = wx.Button(p, label="S&top")
        self.cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.cancel.set())
        self.cancel_btn.Hide()
        row.Add(self.cancel_btn)
        main.Add(row, 0, wx.ALL, 8)
        self.status = wx.StaticText(p, label="")
        main.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        p.SetSizer(main)
        self.panel = p
        font = self.search_box.GetFont()
        font.SetPointSize(font.GetPointSize() + 3)
        for c in (self.search_box, self.list, self.status):
            c.SetFont(font)
        name_control(self.search_box, "Search by title or artist")
        name_control(self.list, "Songs")
        self._menus()

        self.say_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: speak(self.result_text(), True), self.say_timer)
        self.search_box.Bind(wx.EVT_TEXT, self.on_type)
        self.search_box.Bind(wx.EVT_TEXT_ENTER, lambda e: self.go_to_list())
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, self.on_open)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.refresh()
        self.search_box.SetFocus()
        self.Centre()

    def _menus(self):
        bar = wx.MenuBar()

        def menu(title, items):
            m = wx.Menu()
            for text, handler, *ident in items:
                if text is None:
                    m.AppendSeparator()
                    continue
                item = m.Append(ident[0] if ident else wx.ID_ANY, text)
                self.Bind(wx.EVT_MENU, handler, item)
            bar.Append(m, title)

        menu("&File", [
            ("&Add a song...\tCtrl+N", self.on_add),
            ("Add a &folder of songs...\tCtrl+Shift+N", self.on_add_folder),
            (None, None),
            ("&Save all songs as one file...\tCtrl+S", self.on_export),
            ("&Load songs from a saved file...\tCtrl+O", self.on_load),
            (None, None),
            ("E&xit" + ("\tCtrl+Q" if MAC else "\tAlt+F4"), lambda e: self.Close(), wx.ID_EXIT),
        ])
        if MAC:  # Mac apps need an Edit menu for copy and paste to work
            menu("Edit", [(f"{t}\tCtrl+{k}", lambda e, a=a: self.on_edit(a)) for t, k, a in (
                ("Cut", "X", "Cut"), ("Copy", "C", "Copy"), ("Paste", "V", "Paste"),
                ("Select All", "A", "SelectAll"))])
        menu("S&ong", [
            ("Go to &search\tCtrl+F", lambda e: self.go_to_search()),
            ("&Read song", self.on_open),
            ("&Open PDF\tCtrl+Enter", self.on_open_pdf),
            ("&Remove from list..." + ("\tCtrl+Back" if MAC else ""), self.on_remove),
        ])
        menu("&Help", [
            ("&Keyboard shortcuts" + ("\tCtrl+/" if MAC else "\tF1"), self.on_help),
            ("&About", lambda e: self.message(
                "About", f"{APP_NAME} version {APP_VERSION}. {songs(len(self.library.songs))}."), wx.ID_ABOUT),
        ])
        self.SetMenuBar(bar)

    # ---------------- searching ----------------
    def result_text(self):
        if not self.library.songs:
            return "No songs yet. Use Add a song, or Add a folder of songs in the File menu."
        if not self.search_box.GetValue().strip():
            return songs(len(self.shown))
        return f"{songs(len(self.shown))} found" if self.shown else "No songs found"

    def refresh(self, select=None):
        self.shown = self.library.search(self.search_box.GetValue())
        self.list.Set([s.label() for s in self.shown])
        if self.shown:
            names = [s.filename for s in self.shown]
            self.list.SetSelection(names.index(select) if select in names else 0)
        if not self.busy:
            self.status.SetLabel(self.result_text())

    def on_type(self, event):
        self.refresh()
        self.say_timer.StartOnce(700)  # wait for a pause in typing before speaking

    def go_to_search(self):
        self.search_box.SetFocus()
        self.search_box.SelectAll()

    def go_to_list(self):
        self.say_timer.Stop()
        if self.shown:
            self.list.SetFocus()
        else:
            speak(self.result_text(), True)

    def on_key(self, event):
        code, focus = event.GetKeyCode(), wx.Window.FindFocus()
        if code == wx.WXK_ESCAPE and self.search_box.GetValue():
            self.search_box.Clear()
            self.search_box.SetFocus()
        elif focus is self.search_box and code == wx.WXK_DOWN:
            self.go_to_list()
        elif focus is self.list and code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            if event.ControlDown():
                self.on_open_pdf()
            else:
                self.on_open()
        elif focus is self.list and code == wx.WXK_DELETE:
            self.on_remove()
        else:
            event.Skip()

    def selected(self):
        i = self.list.GetSelection()
        return self.shown[i] if 0 <= i < len(self.shown) else None

    def on_open(self, event=None):
        """Read the song as text, whatever kind of PDF it is."""
        song = self.selected()
        if not song:
            speak("Choose a song first.", True)
            return
        if self.reading:
            speak("Still getting the last song ready.", True)
            return
        self.reading = True
        path, folder = self.library.path(song), self.library.text_folder

        def picture():
            wx.CallAfter(speak, "This PDF is a picture. Recognising the text.", True)
            wx.CallAfter(self.status.SetLabel, "Recognising the text.")

        def run():
            text = problem = None
            recognised = False
            try:
                text, recognised = reader.read(path, folder, picture)
            except Exception as e:
                problem = str(e) or type(e).__name__
            wx.CallAfter(self.show_song, song, text, recognised, problem)

        threading.Thread(target=run, daemon=True).start()

    def show_song(self, song, text, recognised, problem):
        self.reading = False
        if not self.busy:
            self.status.SetLabel(self.result_text())
        if not text:
            why = f"The text could not be read. {problem}" if problem else "No text was found in this PDF."
            with wx.MessageDialog(self, why + " Open the PDF instead?", song.label(),
                                  wx.YES_NO | wx.YES_DEFAULT) as dlg:
                if dlg.ShowModal() == wx.ID_YES:
                    self.on_open_pdf()
            return
        self.reader_window = ReaderWindow(self, song.label(), text, recognised)
        self.reader_window.ShowModal()
        self.reader_window.Destroy()
        self.reader_window = None
        self.list.SetFocus()

    def on_open_pdf(self, event=None):
        song = self.selected()
        if not song:
            speak("Choose a song first.", True)
            return
        speak(f"Opening {song.title}", True)
        try:
            open_file(self.library.path(song))
        except OSError:
            self.message("Can't open the PDF", "No program on this computer is set to open PDF files.")

    # ---------------- adding and removing ----------------
    def message(self, title, text):
        wx.MessageBox(text, title, wx.OK, self)

    def ready(self):
        if self.busy:
            speak("Wait until the songs have finished copying.", True)
        return not self.busy

    def on_add(self, event=None):
        if not self.ready():
            return
        with wx.FileDialog(self, "Choose one or more song PDFs", wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as dlg:
            paths = dlg.GetPaths() if dlg.ShowModal() == wx.ID_OK else []
        if len(paths) == 1:
            title, artist = library.split_name(os.path.basename(paths[0]))
            with SongDialog(self, title, artist) as dlg:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                title = dlg.title_box.GetValue().strip() or title
                artist = dlg.artist_box.GetValue().strip()
            self.add_songs([(paths[0], title, artist)])
        elif paths:
            self.add_songs([(p, *library.split_name(os.path.basename(p))) for p in paths])

    def add_songs(self, items):
        names, problem = [], None
        for path, title, artist in items:
            try:
                names.append(self.library.add(path, title, artist))
            except OSError as e:
                problem = e.strerror or str(e)
        self.library.reload()
        self.search_box.ChangeValue("")
        self.refresh(names[0] if names else None)
        if names:
            self.list.SetFocus()
            speak(f"Added {items[0][1]}" if len(items) == 1 else f"{songs(len(names))} added", True)
        if problem:
            self.message("Some songs weren't added", f"The file could not be copied. {problem}")

    def on_add_folder(self, event=None):
        if not self.ready():
            return
        with wx.DirDialog(self, "Choose a folder of song PDFs", style=wx.DD_DEFAULT_STYLE) as dlg:
            path = dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None
        if path:
            self.start_import(path)

    def on_load(self, event=None):
        if not self.ready():
            return
        with wx.FileDialog(self, "Choose your saved song library", wildcard=WILDCARD,
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            path = dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None
        if path:
            self.start_import(path)

    def on_remove(self, event=None):
        song = self.selected()
        if not song or not self.ready():
            return
        with wx.MessageDialog(self, f"Remove {song.label()} from your songs?", "Remove song",
                              wx.YES_NO | wx.NO_DEFAULT) as dlg:
            if dlg.ShowModal() != wx.ID_YES:
                return
        i = self.list.GetSelection()
        try:
            self.library.remove(song)
        except OSError:
            self.message("Can't remove the song", "Close its PDF first, then try again.")
            return
        self.library.reload()
        self.refresh()
        if self.shown:
            self.list.SetSelection(min(i, len(self.shown) - 1))
        speak("Removed", True)

    # ---------------- long jobs ----------------
    def _job(self, doing, work, done):
        """Run work(progress) in the background, then done(result, error)."""
        self.busy = True
        self.cancel.clear()
        self.status.SetLabel(doing)
        speak(doing, True)
        last = [-1]

        def progress(n, total):
            percent = n * 100 // max(total, 1)
            if percent != last[0]:
                last[0] = percent
                wx.CallAfter(self.status.SetLabel, f"{doing} {percent} percent, {n:,} of {total:,}")

        def run():
            result = error = None
            try:
                result = work(progress)
            except Exception as e:
                error = e
            wx.CallAfter(finish, result, error)

        def finish(result, error):
            self.busy = False
            self.cancel_btn.Hide()
            done(result, error)

        threading.Thread(target=run, daemon=True).start()

    def start_import(self, source):
        self.cancel_btn.Show()
        self.panel.Layout()

        def done(result, error):
            self.library.reload()
            self.refresh()
            if error:
                self.message("Songs weren't added", f"That folder or file could not be read. {error}")
                return
            added, already, failed = result
            text = f"{songs(added)} added."
            if already:
                text += f" {already:,} were already here."
            if failed:
                text += f" {failed:,} could not be copied."
            if self.cancel.is_set():
                text = "Stopped. " + text
            text += f" You have {songs(len(self.library.songs))}."
            self.status.SetLabel(text)
            self.search_box.SetFocus()
            speak(text, True)

        self._job("Copying your songs.",
                  lambda progress: self.library.import_from(source, progress, self.cancel.is_set), done)

    def on_export(self, event=None):
        if not self.ready():
            return
        if not self.library.songs:
            speak("There are no songs to save yet.", True)
            return
        with wx.FileDialog(self, "Save all your songs as one file", wildcard=WILDCARD,
                           defaultDir=os.path.expanduser("~/Downloads"),
                           defaultFile="My songs" + library.LIBRARY_EXT,
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            path = dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None
        if path:
            self.start_export(path)

    def start_export(self, path):
        if not path.lower().endswith(library.LIBRARY_EXT):
            path += library.LIBRARY_EXT

        def done(result, error):
            text = (f"The file could not be saved. {error}" if error
                    else f"Saved {songs(len(self.library.songs))} as {os.path.basename(path)}.")
            self.status.SetLabel(text)
            speak(text, True)

        self._job("Saving your songs.", lambda progress: self.library.export_to(path, progress), done)

    def first_run(self):
        """With no songs yet, offer the collection in Downloads."""
        if self.library.songs:
            return
        found = library.find_collection()
        if found:
            if os.path.isdir(found):
                what = f"a folder called {os.path.basename(found)} with {songs(library.count_pdfs(found))}"
            else:
                what = f"a saved song library called {os.path.basename(found)}"
            with wx.MessageDialog(self, f"There is {what} in your Downloads. Add all of them now?",
                                  "Welcome to Song PDF Search", wx.YES_NO | wx.YES_DEFAULT) as dlg:
                if dlg.ShowModal() == wx.ID_YES:
                    self.start_import(found)
                    return
        speak(self.result_text())

    # ---------------- other ----------------
    def on_edit(self, action):
        focus = wx.Window.FindFocus()
        if isinstance(focus, wx.TextCtrl):
            getattr(focus, action)()

    def on_help(self, event=None):
        with wx.Dialog(self, title="Keyboard shortcuts",
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER) as dlg:
            sizer = wx.BoxSizer(wx.VERTICAL)
            text = wx.TextCtrl(dlg, value=HELP_TEXT, size=(600, 340), style=wx.TE_MULTILINE | wx.TE_READONLY)
            sizer.Add(text, 1, wx.EXPAND | wx.ALL, 8)
            close = wx.Button(dlg, wx.ID_CANCEL, "Close")
            sizer.Add(close, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
            dlg.SetSizerAndFit(sizer)
            name_control(text, "Keyboard shortcuts")
            text.SetFocus()
            dlg.ShowModal()

    def on_close(self, event):
        if self.busy and event.CanVeto():
            with wx.MessageDialog(self, "Songs are still being copied. Close anyway?", APP_NAME,
                                  wx.YES_NO | wx.NO_DEFAULT) as dlg:
                if dlg.ShowModal() != wx.ID_YES:
                    event.Veto()
                    return
        self.cancel.set()
        event.Skip()


def main():
    if "--self-test" in sys.argv:
        import self_test

        self_test.run(sys.argv[-1])
    app = wx.App(False)
    app.SetAppName(APP_NAME)
    frame = MainFrame()
    frame.Show()
    frame.Raise()
    wx.CallLater(600, frame.first_run)
    app.MainLoop()


if __name__ == "__main__":
    main()
