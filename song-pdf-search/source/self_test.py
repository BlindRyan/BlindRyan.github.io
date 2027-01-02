"""Checks the whole app with made-up songs. Run with --self-test report.txt"""

import faulthandler
import os
import sys
import tempfile
import time
import traceback

import wx


def squash(text):
    return " ".join(text.split())


LINES = [("Made Up Song", 720), ("Verse 1", 660), ("C      G", 640), ("Walking by the river", 625)]


def text_pdf(folder, turn):
    """A small PDF with real text, stored sideways if turn isn't 0."""
    # Text is placed so that it looks upright once the page is turned.
    place = {0: "1 0 0 1 72 {0}", 90: "0 1 -1 0 {1} 72", 180: "-1 0 0 -1 540 {1}", 270: "0 -1 1 0 {0} 540"}[turn]
    size = "612 792" if turn in (0, 180) else "792 612"
    stream = "BT /F1 12 Tf " + " ".join(f"{place.format(y, 792 - y)} Tm ({t}) Tj" for t, y in LINES) + " ET"
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size}] /Rotate {turn} /Contents 4 0 R "
             "/Resources << /Font << /F1 5 0 R >> >> >>",
             f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
             "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"]
    data, places = "%PDF-1.4\n", []
    for i, part in enumerate(parts, 1):
        places.append(len(data))
        data += f"{i} 0 obj\n{part}\nendobj\n"
    xref = len(data)
    data += f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n" + "".join(f"{p:010} 00000 n \n" for p in places)
    data += f"trailer << /Size {len(parts) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path = os.path.join(folder, f"turn{turn}.pdf")
    with open(path, "w", newline="") as f:
        f.write(data)
    return path


def picture_pdf(folder):
    """A PDF that is only a picture of a page, like a scan."""
    from PIL import Image, ImageDraw, ImageFont
    page = Image.new("RGB", (1700, 2200), "white")
    draw, font = ImageDraw.Draw(page), ImageFont.load_default(size=44)
    for i, line in enumerate(("Made Up Song", "", "Verse 1", "C                    G7", "Walking by the river",
                              "Am                   F", "Singing with the rain")):
        draw.text((180, 200 + i * 70), line, fill="black", font=font)
    path = os.path.join(folder, "picture.pdf")
    page.save(path, resolution=200)
    return path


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
        f.on_open_pdf()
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
        # Reading songs: real text, a sideways page, and a page that is only a picture.
        for turn in (0, 90, 180, 270):
            text, recognised = app_module.reader.read(text_pdf(temp, turn), temp)
            assert not recognised and "Verse 1\nC      G\nWalking by the river" in text.replace("  \n", "\n") or squash(
                text) == "Made Up Song Verse 1 C G Walking by the river", (turn, text)
        picture = picture_pdf(temp)
        name = f.library.add(picture, "Picture Song", "")
        f.library.reload()
        find("picture song")
        assert f.selected().filename == name
        if sys.platform in ("darwin", "win32"):
            start = time.time()
            f.on_open()
            yield lambda: f.reader_window is not None and f.reader_window.text.GetValue()
            first = time.time() - start
            text = f.reader_window.text.GetValue()
            note(f"Recognised in {first:.1f} seconds:", repr(text))
            assert "walking by the river" in squash(text).lower(), text
            assert any("picture" in s for s in spoken), spoken[-4:]
            if app_module.MAC:
                note("Reader name:", str(app_module.mac_support.native(f.reader_window.text).accessibilityLabel()))
            f.reader_window.EndModal(wx.ID_CANCEL)
            yield lambda: f.reader_window is None
            start = time.time()
            again, _ = app_module.reader.read(f.library.path(f.selected()), f.library.text_folder)
            note(f"Second time: {time.time() - start:.2f} seconds")
            assert again == text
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
