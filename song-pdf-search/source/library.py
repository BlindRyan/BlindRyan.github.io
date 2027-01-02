"""The song library: a folder of PDF files that belongs to the app.

The file name holds the details, as in "Song title  -  Artist.pdf".
"""

import os
import re
import shutil
import sys
import unicodedata
import zipfile

LIBRARY_EXT = ".songlibrary"  # a zip file under another name, so Macs don't unpack it


def data_folder():
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Song PDF Search")


def plain(text):
    """Text for searching: no accents, capitals or punctuation."""
    text = unicodedata.normalize("NFKD", text).lower().replace("&", " and ")
    text = re.sub(r"['\u2019\u2018`\u0300-\u036f]", "", text)
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


def split_name(filename):
    """(title, artist) from a file name."""
    stem = os.path.splitext(filename)[0].strip()
    title, artist = stem, ""
    m = re.match(r"(.+?)\s+[-\u2013\u2014]\s+(.+)$", stem)
    if m:
        title, artist = m.groups()

    def tidy(text):  # "Bent_" is another copy of "Bent"; "Bent _Harp" is for harp
        return " ".join(text.replace("_", " ").split())

    return tidy(title) or stem, tidy(artist)


def file_name(title, artist):
    def safe(text):
        return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", text)).strip(" .")

    title, artist = safe(title)[:120] or "Untitled", safe(artist)[:80]
    return (f"{title}  -  {artist}" if artist else title) + ".pdf"


class Song:
    def __init__(self, filename):
        self.filename = filename
        self.title, self.artist = split_name(filename)
        self.version = 1
        self.words = plain(f"{self.title} {self.artist}")

    def label(self):
        text = self.title
        if self.artist:
            text += f", by {self.artist}"
        if self.version > 1:
            text += f", version {self.version}"
        return text


class Library:
    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.songs = []
        self.reload()

    def reload(self):
        names = [e.name for e in os.scandir(self.folder)
                 if e.name.lower().endswith(".pdf") and not e.name.startswith(".")]
        songs = [Song(n) for n in names]
        songs.sort(key=lambda s: (plain(s.title), plain(s.artist), len(s.filename), s.filename))
        seen = {}
        for s in songs:
            key = (plain(s.title), plain(s.artist))
            seen[key] = s.version = seen.get(key, 0) + 1
        self.songs = songs

    def search(self, text):
        words = plain(text).split()
        found = [s for s in self.songs if all(w in s.words for w in words)]
        if words:  # songs that start with what was typed come first
            start = " ".join(words)
            found.sort(key=lambda s: not s.words.startswith(start))
        return found

    def path(self, song):
        return os.path.join(self.folder, song.filename)

    @property
    def text_folder(self):
        """Where text recognised from pictures is kept."""
        return os.path.join(os.path.dirname(self.folder), "Recognised text")

    def _free(self, name):
        stem, n = name[:-4], 2
        while os.path.exists(os.path.join(self.folder, name)):
            name = f"{stem} ({n}).pdf"
            n += 1
        return name

    def add(self, source, title, artist):
        """Copy one PDF in. Returns its file name."""
        name = self._free(file_name(title, artist))
        temp = os.path.join(self.folder, name + ".part")
        try:
            shutil.copyfile(source, temp)
            os.replace(temp, os.path.join(self.folder, name))
        finally:
            if os.path.exists(temp):
                os.remove(temp)
        return name

    def remove(self, song):
        """Move a song out of the library. It's kept in a Removed songs folder."""
        bin_folder = os.path.join(os.path.dirname(self.folder), "Removed songs")
        os.makedirs(bin_folder, exist_ok=True)
        os.replace(self.path(song), os.path.join(bin_folder, song.filename))

    def _copy_in(self, name, size, opener):
        """Copy a file unless the library already has it. True if it was added."""
        target = os.path.join(self.folder, name)
        if os.path.exists(target) and os.path.getsize(target) == size:
            return False
        target = os.path.join(self.folder, self._free(name))
        with opener() as source, open(target + ".part", "wb") as out:
            shutil.copyfileobj(source, out)
        os.replace(target + ".part", target)
        return True

    def import_from(self, source, progress=lambda done, total: None, cancelled=lambda: False):
        """Bring in every PDF from a folder or a saved library.

        Returns (added, already here, failed).
        """
        added = already = failed = 0
        archive = None
        try:
            if os.path.isdir(source):
                items = []
                for folder, _, names in os.walk(source):
                    for n in names:
                        if n.lower().endswith(".pdf") and not n.startswith("."):
                            path = os.path.join(folder, n)
                            items.append((n, os.path.getsize(path), lambda p=path: open(p, "rb")))
            else:
                archive = zipfile.ZipFile(source)
                items = []
                for i in archive.infolist():
                    # Only the name is used, so nothing can land outside the library.
                    n = re.split(r"[\\/]", i.filename)[-1]
                    if n.lower().endswith(".pdf") and not n.startswith("."):
                        items.append((n, i.file_size, lambda i=i: archive.open(i)))
            for done, (name, size, opener) in enumerate(items, 1):
                if cancelled():
                    break
                try:
                    if self._copy_in(name, size, opener):
                        added += 1
                    else:
                        already += 1
                except (OSError, zipfile.BadZipFile):
                    failed += 1
                progress(done, len(items))
        finally:
            if archive:
                archive.close()
        return added, already, failed

    def export_to(self, path, progress=lambda done, total: None):
        """Save every song in one file, for another computer."""
        temp = path + ".part"
        try:
            with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as z:
                for done, s in enumerate(self.songs, 1):
                    z.write(self.path(s), s.filename)
                    progress(done, len(self.songs))
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)


def count_pdfs(folder):
    total = 0
    for _, _, names in os.walk(folder):
        total += sum(n.lower().endswith(".pdf") and not n.startswith(".") for n in names)
    return total


def find_collection():
    """Look in Downloads for the songs to start with."""
    downloads = os.path.expanduser("~/Downloads")
    try:
        names = os.listdir(downloads)
    except OSError:
        return None
    saved = [os.path.join(downloads, n) for n in names if n.lower().endswith(LIBRARY_EXT)]
    if saved:
        return max(saved, key=os.path.getmtime)
    folder = os.path.join(downloads, "Song Export")
    return folder if os.path.isdir(folder) and count_pdfs(folder) else None
