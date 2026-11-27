"""Auto-sort: keep an eye on Downloads and file new arrivals.

Only files all readers are sure about are moved; anything uncertain is left
exactly where it is for the person to look at. Every auto-sort is a normal
history batch, so it can be undone like any other.
"""

import os
import threading
import time

from . import history
from .planner import Planner
from .safety import SETTLE_SECONDS


class Watcher:
    def __init__(self, folders, settings, on_sorted=None, interval=15):
        self.folders = folders
        self.settings = settings
        self.on_sorted = on_sorted or (lambda done, folder: None)
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None
        self._known = {}          # path -> mtime when first seen

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        # Files already there when auto-sort starts are left for a manual sort.
        for f in self.folders:
            for p in self._files(f):
                self._known[p] = "existing"
        self._thread = threading.Thread(target=self._run, daemon=True, name="daftar-watch")
        self._thread.start()

    def stop(self):
        self._stop.set()

    @property
    def running(self):
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def _files(self, folder):
        try:
            return [os.path.join(folder, n) for n in os.listdir(folder)
                    if os.path.isfile(os.path.join(folder, n))]
        except OSError:
            return []

    def _run(self):
        planner = None
        while not self._stop.wait(self.interval):
            for folder in self.folders:
                ready = []
                now = time.time()
                for p in self._files(folder):
                    seen = self._known.get(p)
                    if seen == "existing" or seen == "handled":
                        continue
                    try:
                        mtime = os.path.getmtime(p)
                    except OSError:
                        continue
                    if seen is None:
                        self._known[p] = mtime
                    elif seen == mtime and now - mtime >= SETTLE_SECONDS:
                        ready.append(p)       # unchanged since last look: download finished
                    else:
                        self._known[p] = mtime
                if not ready:
                    continue
                planner = planner or Planner(self.settings)
                items = planner.plan_folder(folder, files=ready)
                to_move = [i for i in items if i.status in ("sure", "duplicate")]
                for p in ready:
                    self._known[p] = "handled"
                if to_move:
                    _, done, _ = history.apply(to_move, label="Auto-sort")
                    if done:
                        self.on_sorted(done, folder)
