import sqlite3

from frames.catalog import Frame, FrameCatalog
from frames.content import inspect_rgb8
from frames.geometry import validate_geometry


def intake(db: sqlite3.Connection, frame_id: str, source: str, width: object,
           height: object, original: bytes) -> Frame:
    for value in (frame_id, source):
        if not isinstance(value, str) or not value or value.strip() != value:
            raise ValueError('invalid_text')
    geometry = validate_geometry(width, height)
    content = inspect_rgb8(original, geometry)
    return FrameCatalog(db).store(Frame(frame_id, source, geometry, content))
