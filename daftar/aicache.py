"""Remember the AI's answers, so scanning the same files again is instant."""

import hashlib
import json
import os
import threading

from .settings import app_dir

MAX_ENTRIES = 5000


class AICache:
    def __init__(self, path=None):
        self.path = path or os.path.join(app_dir(), "ai_cache.json")
        self._lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def _key(k):
        return hashlib.sha256(k.encode("utf-8")).hexdigest()

    def get(self, k):
        return self.data.get(self._key(k))

    def put(self, k, value):
        with self._lock:
            self.data[self._key(k)] = value
            if len(self.data) > MAX_ENTRIES:
                for old in list(self.data)[: len(self.data) - MAX_ENTRIES]:
                    del self.data[old]
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
