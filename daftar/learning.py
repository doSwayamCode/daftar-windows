"""Remember the person's corrections so the word-statistics reader improves."""

import json
import os

from .settings import app_dir

MAX_EXAMPLES = 2000


def _path():
    return os.path.join(app_dir(), "learned.json")


def load():
    try:
        with open(_path(), encoding="utf-8") as f:
            return [tuple(x) for x in json.load(f)]
    except (OSError, ValueError):
        return []


def add(doc_type: str, text: str):
    examples = load()
    examples.append((doc_type, text[:4000]))
    with open(_path(), "w", encoding="utf-8") as f:
        json.dump(examples[-MAX_EXAMPLES:], f, ensure_ascii=False)
