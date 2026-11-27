"""Daftar's built-in AI: a small language model that runs on this PC.

How it works, in plain words:
- The model is a ~1 GB file downloaded once from Hugging Face (the main
  public library of open AI models). After that, everything is offline.
- It runs inside llama.cpp, a free engine that runs AI models on an
  ordinary laptop processor, no graphics card needed. Daftar ships the
  engine (llama-server.exe) next to Daftar.exe and starts it in the
  background only while it is needed.
- Daftar talks to it over a private connection on this PC (127.0.0.1),
  which nothing outside the PC can reach.
"""

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request

# Models people can choose. All allow commercial use. The default was picked
# by the benchmark in tests/ai_bench.py (accuracy and speed on Windows).
MODELS = {
    "qwen2.5-1.5b": {
        "name": "Qwen2.5 1.5B (recommended)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "size_mb": 1100, "licence": "Apache 2.0",
    },
    "qwen2.5-0.5b": {
        "name": "Qwen2.5 0.5B (fastest, less accurate)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "file": "qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "size_mb": 400, "licence": "Apache 2.0",
    },
    "llama3.2-1b": {
        "name": "Llama 3.2 1B",
        "url": "https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf",
        "file": "Llama-3.2-1B-Instruct-Q4_K_M.gguf",
        "size_mb": 810, "licence": "Llama 3.2 Community Licence",
    },
}
DEFAULT_MODEL = "qwen2.5-1.5b"


def models_dir():
    if os.environ.get("DAFTAR_MODELS"):
        d = os.environ["DAFTAR_MODELS"]
    elif sys.platform == "win32":
        d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Daftar", "models")
    else:
        d = os.path.join(os.path.expanduser("~"), ".cache", "daftar", "models")
    os.makedirs(d, exist_ok=True)
    return d


def model_path(key=DEFAULT_MODEL):
    return os.path.join(models_dir(), MODELS[key]["file"])


def model_ready(key=DEFAULT_MODEL):
    p = model_path(key)
    return os.path.exists(p) and _is_gguf(p)


def server_binary():
    """Where llama-server is: next to Daftar.exe, in the dev folder, or on PATH."""
    if os.environ.get("DAFTAR_LLAMA_SERVER"):
        return os.environ["DAFTAR_LLAMA_SERVER"]
    exe = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    here = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else \
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for cand in (os.path.join(here, "llama", exe), os.path.join(here, exe)):
        if os.path.exists(cand):
            return cand
    from shutil import which
    return which(exe)


# ----------------------------------------------------------------- download

def download(key=DEFAULT_MODEL, progress=None, cancel=None):
    """Download a model once. Resumes if interrupted. Returns the file path.

    progress(done_bytes, total_bytes); cancel() -> True to stop.
    """
    info = MODELS[key]
    final = model_path(key)
    if model_ready(key):
        return final
    part = final + ".part"
    done = os.path.getsize(part) if os.path.exists(part) else 0
    req = urllib.request.Request(info["url"], headers={"User-Agent": "Daftar"})
    if done:
        req.add_header("Range", f"bytes={done}-")
    with urllib.request.urlopen(req, timeout=60) as r:
        if done and r.status != 206:      # server ignored the resume request
            done = 0
        total = int(r.headers.get("Content-Length", 0)) + done
        with open(part, "ab" if done else "wb") as f:
            while True:
                if cancel and cancel():
                    raise InterruptedError("download cancelled")
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if not _is_gguf(part) or (total and os.path.getsize(part) < total):
        raise IOError("the download is incomplete or damaged; please try again")
    os.replace(part, final)
    return final


def _is_gguf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"GGUF" and os.path.getsize(path) > 50 * 1024 * 1024
    except OSError:
        return False


# ------------------------------------------------------------------- server

class Brain:
    """Starts llama-server with the model, and stops it again."""

    def __init__(self, key=DEFAULT_MODEL, threads=None):
        self.key = key
        self.threads = threads
        self.proc = None
        self.port = None
        self.error = None
        self._lock = threading.Lock()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}" if self.port else None

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def available(self):
        """Can the built-in AI run here? (engine present and model downloaded)"""
        return bool(server_binary()) and model_ready(self.key)

    def start(self, wait=180):
        with self._lock:
            if self.running:
                return True
            binary = server_binary()
            if not binary:
                self.error = "the AI engine (llama-server) is missing from the app folder"
                return False
            if not model_ready(self.key):
                self.error = "the AI model has not been downloaded yet"
                return False
            self.port = _free_port()
            cmd = [binary, "-m", model_path(self.key), "--host", "127.0.0.1",
                   "--port", str(self.port), "-c", "4096"]
            if self.threads:
                cmd += ["-t", str(self.threads)]
            flags = 0x08000000 if sys.platform == "win32" else 0   # no console window
            log = open(os.path.join(models_dir(), "llama-server.log"), "w", encoding="utf-8")
            self.proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=flags)
            deadline = time.time() + wait
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    self.error = f"the AI engine stopped (code {self.proc.returncode}); see {log.name}"
                    self.proc = None
                    return False
                try:
                    with urllib.request.urlopen(f"{self.url}/health", timeout=2) as r:
                        if r.status == 200:
                            self.error = None
                            return True
                except Exception:
                    pass
                time.sleep(0.5)
            self.error = "the AI engine took too long to start"
            self.stop()
            return False

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(10)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.proc = None


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_shared = None


def shared(key=DEFAULT_MODEL):
    """One Brain for the whole app. Stopped automatically when Daftar exits."""
    global _shared
    if _shared is None or _shared.key != key:
        if _shared:
            _shared.stop()
        _shared = Brain(key)
    return _shared


def _stop_shared():
    if _shared is not None:
        _shared.stop()


import atexit   # noqa: E402
atexit.register(_stop_shared)
