"""Turns a song PDF into plain text that a screen reader can read line by line.

Text that is really in the PDF is used when it's there, which is nearly
instant. Pages that are only pictures go through the text recognition built in
to Windows or macOS, and the result is kept so it's only done once.
"""

import hashlib
import os
import re
import sys
import threading
import unicodedata

import pypdfium2

_lock = threading.Lock()  # PDFium can only do one thing at a time


class Piece:
    """A bit of text and where it is. Measured from the top left."""

    __slots__ = ("text", "left", "top", "right", "bottom")

    def __init__(self, text, left, top, right, bottom):
        self.text, self.left, self.top, self.right, self.bottom = text, left, top, right, bottom

    @property
    def middle(self):
        return (self.top + self.bottom) / 2

    @property
    def height(self):
        return self.bottom - self.top


def _page_words(page):
    """The words really in a page, with their places."""
    shown_width, shown_height = page.get_size()
    turn = page.get_rotation()
    textpage = page.get_textpage()
    words, text, box = [], "", None

    def end():
        nonlocal text, box
        if text.strip():
            words.append(Piece(text, box[0], shown_height - box[3], box[2], shown_height - box[1]))
        text, box = "", None

    for i in range(textpage.count_chars()):
        c = textpage.get_text_range(i, 1)
        if not c or c.isspace() or c in "\x00\x02\ufffe":
            end()
            continue
        l, b, r, t = textpage.get_charbox(i, loose=True)
        if turn == 90:  # some pages are stored sideways
            l, b, r, t = b, shown_height - r, t, shown_height - l
        elif turn == 180:
            l, b, r, t = shown_width - r, shown_height - t, shown_width - l, shown_height - b
        elif turn == 270:
            l, b, r, t = shown_width - t, l, shown_width - b, r
        if r <= l or t <= b:
            continue
        if box:
            size = t - b
            if l - box[2] > size * 0.25 or l < box[0] - size * 0.2 or abs((t + b) - (box[1] + box[3])) > size:
                end()
        text += unicodedata.normalize("NFKC", c)
        box = (l, b, r, t) if box is None else (min(l, box[0]), min(b, box[1]), max(r, box[2]), max(t, box[3]))
    end()
    return words


def _lines(pieces):
    """Group pieces that sit side by side."""
    lines = []
    for p in sorted(pieces, key=lambda p: p.middle):
        for line in reversed(lines[-4:]):
            first = line[0]
            if abs(p.middle - first.middle) < 0.45 * min(p.height, first.height):
                line.append(p)
                break
        else:
            lines.append([p])
    for line in lines:
        line.sort(key=lambda p: p.left)
    return lines


def _columns(pieces, width):
    """Split a two-column page, so each column is read from top to bottom.

    Looks for an empty strip near the middle with plenty of lines on each side.
    Returns groups of pieces in reading order.
    """
    lines = _lines(pieces)
    if len(lines) < 10:
        return [pieces]
    best = None
    for step in range(30, 71):
        x = width * step / 100
        crossing = [ln for ln in lines if any(p.left < x < p.right for p in ln)
                    or _joined_across(ln, x)]
        left = [ln for ln in lines if ln not in crossing and ln[0].left < x]
        right = [ln for ln in lines if ln not in crossing and ln[-1].right > x]
        if len(crossing) <= max(2, 0.12 * len(lines)) and min(len(left), len(right)) >= max(5, 0.3 * len(lines)):
            # The right column should start at about the same place on most lines.
            starts = sorted(min(p.left for p in ln if p.left >= x) for ln in right)
            edge = starts[len(starts) // 10]
            tidy = sum(s - edge < width * 0.03 for s in starts) / len(starts)
            if tidy >= 0.35 and (best is None or (len(crossing), -tidy) < best[0]):
                best = ((len(crossing), -tidy), x, crossing)
    if best is None:
        return [pieces]
    _, x, crossing = best
    whole = {id(p) for ln in crossing for p in ln}
    groups, left, right = [], [], []
    for line in lines:  # lines across the whole page, such as titles, divide the columns
        if id(line[0]) in whole:
            groups += [left, right, line]
            left, right = [], []
        else:
            left += [p for p in line if p.left < x]
            right += [p for p in line if p.left >= x]
    return [g for g in groups + [left, right] if g]


def _joined_across(line, x):
    """True when words either side of x are as close as words in a sentence."""
    before = [p for p in line if p.right <= x]
    after = [p for p in line if p.left >= x]
    return bool(before and after) and after[0].left - before[-1].right < 0.9 * line[0].height


def _layout(pieces, width):
    """Plain text lines, keeping chords roughly above their words."""
    out = []
    for group in _columns(pieces, width):
        lines = _lines(group)
        if out and out[-1]:
            out.append("")
        letters = sum(len(p.text) for p in group)
        size = sum(p.right - p.left for p in group) / max(letters, 1) or 1
        edge = min(p.left for p in group)
        last = None
        for line in lines:
            if last is not None and line[0].top - last > 0.9 * line[0].height and out[-1]:
                out.append("")
            last = max(p.bottom for p in line)
            text = ""
            for p in line:
                column = int((p.left - edge) / size)
                text += " " * max(column - len(text), 1 if text else 0) + p.text
            out.append(text.rstrip())
    return out


def _readable(words):
    """False for a page with no text, or with text that came out as nonsense."""
    text = "".join(w.text for w in words)
    good = sum(c.isalnum() and ord(c) < 0x2000 for c in text)
    strange = sum(unicodedata.category(c) in ("Co", "Cn", "Cc") or c == "\ufffd" for c in text)
    return good >= 25 and strange < 0.2 * len(text)


def _has_picture(page):
    return any(True for _ in page.get_objects(filter=[3], max_depth=3))  # 3 means image


def _clean(lines):
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n")


# ---------------- text recognition ----------------
def _recognise_windows(image):
    import asyncio

    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    biggest = OcrEngine.max_image_dimension
    if max(image.size) > biggest:
        image.thumbnail((biggest, biggest))
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        from winrt.windows.globalization import Language

        engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise RuntimeError("Windows text recognition isn't installed. Add it in Windows Settings, "
                           "under Language, in your language's optional features.")
    writer = DataWriter()
    writer.write_bytes(image.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height)

    async def go():
        return await engine.recognize_async(bitmap)

    found = []
    for line in asyncio.run(go()).lines:
        for w in line.words:
            b = w.bounding_rect
            found.append(Piece(w.text, b.x, b.y, b.x + b.width, b.y + b.height))
    return found, image.width


def _recognise_mac(image):
    import io

    import objc
    import Vision
    from Foundation import NSData

    data = io.BytesIO()
    image.save(data, "PNG")
    found = []
    with objc.autorelease_pool():
        raw = NSData.dataWithBytes_length_(data.getvalue(), len(data.getvalue()))
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(raw, None)
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesLanguageCorrection_(True)
        ok, error = handler.performRequests_error_([request], None)
        if not ok:
            raise RuntimeError(str(error))
        for seen in request.results() or []:
            b = seen.boundingBox()
            w, h = image.size
            found.append(Piece(str(seen.topCandidates_(1)[0].string()), b.origin.x * w,
                               (1 - b.origin.y - b.size.height) * h, (b.origin.x + b.size.width) * w,
                               (1 - b.origin.y) * h))
    return found, image.width


def recognise(image):
    if sys.platform == "win32":
        return _recognise_windows(image)
    if sys.platform == "darwin":
        return _recognise_mac(image)
    raise RuntimeError("Text recognition isn't available on this computer.")


# ---------------- the whole job ----------------
def _cache_file(path, folder):
    with open(path, "rb") as f:
        return os.path.join(folder, hashlib.sha256(f.read()).hexdigest()[:32] + ".txt")


def read(path, cache_folder, on_recognise=lambda: None):
    """Returns (text, recognised). recognised is True when any page was a picture."""
    with _lock:
        with pypdfium2.PdfDocument(path) as pdf:
            saved = None
            pages, recognised = [], False
            for page in pdf:
                words = _page_words(page)
                if not _readable(words) and (not words or _has_picture(page) or len(words) > 20):
                    if not recognised:
                        recognised = True
                        saved = _cache_file(path, cache_folder)
                        if os.path.exists(saved):
                            with open(saved, encoding="utf-8") as f:
                                return f.read(), True
                        on_recognise()
                    image = page.render(scale=300 / 72).to_pil().convert("RGB")
                    found, width = recognise(image)
                    lines = _layout(found, width) if found else []
                else:
                    lines = _layout(words, page.get_width()) if words else []
                if lines:
                    pages.append(_clean(lines))
    text = "\n\n".join(pages)
    if recognised and text:
        os.makedirs(cache_folder, exist_ok=True)
        with open(saved, "w", encoding="utf-8") as f:
            f.write(text)
    return text, recognised
