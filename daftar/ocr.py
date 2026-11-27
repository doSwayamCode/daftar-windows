"""OCR: reading text out of images (scans, phone photos, screenshots).

On Windows we use the OCR engine built into Windows 10 and 11, so nothing
extra needs installing and nothing leaves the PC. For Hindi, the person adds
the Hindi language in Windows Settings. On other systems (used for testing)
we fall back to Tesseract if it is installed.
"""

import asyncio
import os
import shutil
import sys
import tempfile

_backend = None
_backend_name = "none"


def _windows_ocr():
    _init_thread()
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage import FileAccessMode, StorageFile

    engines = []
    for tag in ("en-US", "en-IN", "hi"):
        try:
            lang = Language(tag)
            if OcrEngine.is_language_supported(lang):
                eng = OcrEngine.try_create_from_language(lang)
                if eng is not None:
                    engines.append((tag, eng))
        except Exception:
            pass
    if not engines:
        eng = OcrEngine.try_create_from_user_profile_languages()
        if eng is None:
            raise RuntimeError("Windows OCR has no language installed")
        engines.append(("profile", eng))

    async def run(path):
        f = await StorageFile.get_file_from_path_async(os.path.abspath(path))
        stream = await f.open_async(FileAccessMode.READ)
        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        texts = []
        for tag, eng in engines:
            result = await eng.recognize_async(bitmap)
            lines = [ln.text for ln in result.lines]
            if tag == "hi" and texts and not any(_has_devanagari(t) for t in lines):
                continue   # Hindi engine added nothing new
            texts.append("\n".join(lines))
        return "\n".join(t for t in texts if t.strip())

    def ocr(path):
        _init_thread()
        return asyncio.run(run(path))

    return ocr


def _init_thread():
    """Windows' OCR is a WinRT service; each thread that calls it must join
    the Windows runtime first. Scans run on a background thread."""
    for mod, fn in (("winrt.runtime", "init_apartment"), ("winrt._winrt", "init_apartment")):
        try:
            m = __import__(mod, fromlist=[fn])
            mta = getattr(m, "MTA", 1)
            getattr(m, fn)(mta)
            return
        except Exception:
            continue


def _tesseract_ocr():
    import pytesseract
    from PIL import Image

    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract not installed")
    langs = pytesseract.get_languages(config="")
    lang = "eng+hin" if "hin" in langs else "eng"

    def ocr(path):
        with Image.open(path) as im:
            return pytesseract.image_to_string(im, lang=lang)

    return ocr


def _has_devanagari(s: str) -> bool:
    return any("ऀ" <= c <= "ॿ" for c in s)


def backend_name() -> str:
    _load()
    return _backend_name


def _load():
    global _backend, _backend_name
    if _backend is not None or _backend_name == "unavailable":
        return
    makers = [("windows", _windows_ocr)] if sys.platform == "win32" else []
    makers.append(("tesseract", _tesseract_ocr))
    for name, make in makers:
        try:
            _backend, _backend_name = make(), name
            return
        except Exception:
            continue
    _backend_name = "unavailable"


def image_to_text(path: str) -> str:
    """Text in an image, or '' if no OCR engine is available."""
    _load()
    if _backend is None:
        return ""
    # Windows OCR cannot open every format; convert unusual ones to PNG first.
    tmp = None
    try:
        ext = os.path.splitext(path)[1].lower()
        if ext in (".webp", ".heic", ".tif", ".tiff") or _too_big(path):
            tmp = _as_png(path)
            if tmp:
                path = tmp
        return _backend(path) or ""
    except Exception:
        return ""
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def pil_to_text(image) -> str:
    """OCR a PIL image (used for scanned PDF pages)."""
    fd, tmp = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        image.save(tmp)
        return image_to_text(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


_MAX_SIDE = 4000   # Windows OCR refuses very large images


def _too_big(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return max(im.size) > _MAX_SIDE
    except Exception:
        return False


def _as_png(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((_MAX_SIDE, _MAX_SIDE))
            fd, tmp = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            im.save(tmp)
            return tmp
    except Exception:
        return None
