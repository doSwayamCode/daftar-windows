"""Check that OCR works the way the app uses it: from a background thread.

Prints what it read. Exits 1 if no OCR engine is available or nothing useful
was read, so the build log shows the problem clearly.
"""

import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from daftar import ocr          # noqa: E402
from samples import ORDER_RECEIPT, _png_with_text   # noqa: E402

path = os.path.join(tempfile.mkdtemp(), "receipt.png")
_png_with_text(path, ORDER_RECEIPT)
result = {}


def work():
    try:
        result["text"] = ocr.image_to_text(path)
    except Exception as e:      # pragma: no cover
        result["error"] = repr(e)


t = threading.Thread(target=work)
t.start()
t.join(120)
print("OCR engine:", ocr.backend_name())
print("Error:", result.get("error"))
print("--- text read ---")
print(result.get("text", ""))
ok = "swiggy" in result.get("text", "").lower() and "444" in result.get("text", "")
print("OCR smoke test:", "PASSED" if ok else "FAILED")
sys.exit(0 if ok else 1)
