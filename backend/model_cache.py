"""Small in-process response cache for repeated model requests.

The cache intentionally stays in memory. It avoids repeated paid calls during a
single ResearchBox session without persisting prompts or paper text to disk.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

TTL = 24 * 60 * 60
MAX_ITEMS = 256


@dataclass(frozen=True)
class Entry:
    text: str
    usage: dict
    created: float


_lock = threading.RLock()
_items: OrderedDict[str, Entry] = OrderedDict()


def key(*parts: str) -> str:
    data = "\x1f".join(parts).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def get(cache_key: str) -> Entry | None:
    now = time.monotonic()
    with _lock:
        item = _items.get(cache_key)
        if not item:
            return None
        if now - item.created > TTL:
            _items.pop(cache_key, None)
            return None
        _items.move_to_end(cache_key)
        return item


def put(cache_key: str, text: str, usage: dict) -> None:
    with _lock:
        _items[cache_key] = Entry(
            text=text, usage=dict(usage), created=time.monotonic()
        )
        _items.move_to_end(cache_key)
        while len(_items) > MAX_ITEMS:
            _items.popitem(last=False)


def clear() -> None:
    with _lock:
        _items.clear()
