"""Saving raw responses to disk."""
import json


def save_atomic(path, obj):
    """Write to a temp file first, then rename, so a crash never leaves half a file."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
