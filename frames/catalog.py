import sqlite3
from dataclasses import dataclass

from frames.content import FrameContent
from frames.geometry import Geometry


@dataclass(frozen=True, slots=True)
class Frame:
    frame_id: str
    source: str
    geometry: Geometry
    content: FrameContent

    def metadata(self) -> dict:
        return {
            'frame_id': self.frame_id,
            'source': self.source,
            'width': self.geometry.width,
            'height': self.geometry.height,
            'sha256': self.content.sha256,
        }


class FrameCatalog:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS frames (
                frame_id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                width INTEGER NOT NULL CHECK (width > 0),
                height INTEGER NOT NULL CHECK (height > 0),
                sha256 TEXT NOT NULL,
                original BLOB NOT NULL
            )
        ''')

    def store(self, frame: Frame) -> Frame:
        previous = self.get(frame.frame_id)
        if previous is not None:
            if previous != frame:
                raise FileExistsError('frame_conflict')
            return previous
        self.db.execute(
            'INSERT INTO frames (frame_id, source, width, height, sha256, original) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (frame.frame_id, frame.source, frame.geometry.width,
             frame.geometry.height, frame.content.sha256, frame.content.original),
        )
        return frame

    def get(self, frame_id: str) -> Frame | None:
        row = self.db.execute(
            'SELECT source, width, height, sha256, original FROM frames WHERE frame_id = ?',
            (frame_id,),
        ).fetchone()
        if row is None:
            return None
        source, width, height, digest, original = row
        return Frame(frame_id, source, Geometry(width, height), FrameContent(original, digest))

    def exists(self, frame_id: str) -> bool:
        return self.db.execute(
            'SELECT 1 FROM frames WHERE frame_id = ?', (frame_id,)
        ).fetchone() is not None
