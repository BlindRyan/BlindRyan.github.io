"""Checks the whole app with made-up songs. Run with --self-test report.txt"""

import faulthandler
import os
import sys
import tempfile
import time
import traceback

import wx


def run(report_path):
    import __main__ as app_module
    if not hasattr(app_module, "MainFrame"):
        import song_pdf_search as app_module
    import library
    out = open(report_path, "w", encoding="utf-8")
    faulthandler.dump_traceback_later(150, exit=True, file=out)
    temp = tempfile.mkdtemp()
    spoken, opened = [], []
    app_module.speak = lambda text, interrupt=False: spoken.append(text)
    app_module.open_file = opened.append

    def note(*parts):
        print(*parts, file=out, flush=True)

    names = ["Blue Lamp  -  The Examples.pdf", "Blue Lamp__.pdf", "Blue Lamp.pdf",
             "Caf\u00e9 Rain  -  Ana & Lou.pdf", "Don\u2019t Wait Up  -  Made Up Band.pdf"]
    names += [f"Practice Song {i:04}.pdf" for i in range(3000)]
    export = os.path.join(temp, "Song Export")
    os.makedirs(os.path.join(export, "more"))
    for i, n in enumerate(names):
        with open(os.path.join(export, "more" if i % 2 else "", n), "wb") as f:
            f.write(b"%PDF-1.4 " + n.encode() * 20)

    app = wx.App(False)
    f = app_module.MainFrame(os.path.join(temp, "one", "Songs"))
    f.Show()

    def steps():
        yield lambda: wx.Window.FindFocus() is not None or time.time() - began > 5
        f.start_import(export)
        yield lambda: not f.busy
        assert len(f.library.songs) == len(names) and f.list.GetCount() == len(names), spoken
        note(spoken[-1])
        f.start_import(export)
        yield lambda: not f.busy
        assert "already here" in spoken[-1] and len(f.library.songs) == len(names)

        def find(text):
            start = time.time()
            f.search_box.SetValue(text)
            assert time.time() - start < 2
            return list(f.list.GetStrings())

        assert find("blue lamp") == ["Blue Lamp", "Blue Lamp, version 2", "Blue Lamp, by The Examples"], find("blue lamp")
        assert find("examples BLUE") == ["Blue Lamp, by The Examples"]
        assert find("cafe lou") == ["Caf\u00e9 Rain, by Ana & Lou"]
        assert find("ana and lou") and find("dont wait") == ["Don\u2019t Wait Up, by Made Up Band"]
        now = time.time()
        yield lambda: time.time() - now > 1.2
        assert spoken[-1] == "1 song found", spoken[-3:]
        assert find("zzzz") == [] and f.result_text() == "No songs found"
        find("examples")
        f.on_open()
        assert os.path.isfile(opened[-1]) and "Examples" in opened[-1]

        new = os.path.join(temp, "scan.pdf")
        with open(new, "wb") as x:
            x.write(b"%PDF-1.4 new")
        f.add_songs([(new, "What: a / Song?", "New Singer")])
        assert f.selected().label() == "What a Song, by New Singer", f.selected().label()
        assert spoken[-1].startswith("Added")
        saved = os.path.join(temp, "My songs.songlibrary")
        f.start_export(saved)
        yield lambda: not f.busy
        other = library.Library(os.path.join(temp, "two", "Songs"))
        assert other.import_from(saved)[0] == len(names) + 1
        other.reload()
        other.remove(other.search("new singer")[0])
        other.reload()
        assert not other.search("new singer")
        d = app_module.SongDialog(f, "A", "B")
        if app_module.MAC:
            labels = [str(app_module.mac_support.native(c).accessibilityLabel())
                      for c in (f.search_box, f.list, d.title_box, d.artist_box)]
            note("VoiceOver names:", labels)
            assert "None" not in labels
        d.Destroy()
        if sys.platform in ("darwin", "win32"):
            assert app_module._speaker is not None, "no speech"
            note("Speech:", type(app_module._speaker).__name__)

    began = time.time()
    todo, waiting = steps(), [None]

    def tick():
        try:
            if waiting[0] is None or waiting[0]():
                waiting[0] = next(todo)
        except StopIteration:
            note("PASSED", app_module.APP_VERSION, sys.platform, os.uname().machine if hasattr(os, "uname") else "")
            os._exit(0)
        except BaseException:
            note("FAILED", traceback.format_exc())
            os._exit(1)
        wx.CallLater(20, tick)

    wx.CallLater(300, tick)
    app.MainLoop()
