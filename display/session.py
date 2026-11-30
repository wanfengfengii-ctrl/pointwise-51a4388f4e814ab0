import sqlite3
from dataclasses import dataclass

from program.layout import ScreenAssignment, require_screen
from program.release import ShowBookStore


@dataclass(frozen=True, slots=True)
class ScreenState:
    staged_frame: str | None = None
    frame_id: str | None = None
    scene: int | None = None
    sequence: int = 0


class ScreenStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS screens (
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                screen TEXT NOT NULL CHECK (screen IN ('main', 'aux')),
                staged_frame TEXT REFERENCES frames(frame_id),
                frame_id TEXT REFERENCES frames(frame_id),
                scene TEXT,
                sequence INTEGER NOT NULL DEFAULT 0 CHECK (sequence >= 0),
                PRIMARY KEY (show_id, screen),
                CHECK ((sequence = 0 AND frame_id IS NULL AND scene IS NULL)
                    OR (sequence > 0 AND frame_id IS NOT NULL AND scene IS NOT NULL))
            )
        ''')

    def load(self, show_id: str, screen: str) -> ScreenState:
        row = self.db.execute(
            'SELECT staged_frame, frame_id, scene, sequence FROM screens '
            'WHERE show_id = ? AND screen = ?', (show_id, screen),
        ).fetchone()
        if row is None:
            return ScreenState()
        staged_frame, frame_id, scene, sequence = row
        return ScreenState(staged_frame, frame_id, int(scene) if scene is not None else None, sequence)

    def save_stage(self, show_id: str, assignment: ScreenAssignment) -> None:
        self.db.execute('''
            INSERT INTO screens (show_id, screen, staged_frame) VALUES (?, ?, ?)
            ON CONFLICT (show_id, screen) DO UPDATE SET staged_frame = excluded.staged_frame
        ''', (show_id, assignment.screen, assignment.frame_id))

    def advance(self, show_id: str, assignment: ScreenAssignment) -> int:
        changed = self.db.execute('''
            UPDATE screens
            SET staged_frame = NULL, frame_id = ?, scene = ?, sequence = sequence + 1
            WHERE show_id = ? AND screen = ? AND staged_frame = ?
        ''', (assignment.frame_id, str(assignment.scene), show_id,
              assignment.screen, assignment.frame_id))
        if changed.rowcount != 1:
            raise ValueError('frame_not_staged')
        return self.load(show_id, assignment.screen).sequence


def current(db: sqlite3.Connection, show_id: str, screen: str) -> dict | None:
    require_screen(screen)
    ShowBookStore(db).require(show_id)
    state = ScreenStore(db).load(show_id, screen)
    if state.sequence == 0:
        return None
    return {
        'show_id': show_id,
        'screen': screen,
        'frame_id': state.frame_id,
        'scene': state.scene,
        'sequence': state.sequence,
    }
