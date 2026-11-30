import json
import sqlite3
from dataclasses import asdict, dataclass

from frames.catalog import FrameCatalog
from program.drafts import parse_draft
from program.layout import SCREEN_POSITIONS, ScreenAssignment, build_layout
from program.scenes import validate_scenes


@dataclass(frozen=True, slots=True)
class ShowBook:
    show_id: str
    scene_order: tuple[int, ...]
    assignments: tuple[ScreenAssignment, ...]

    def view(self) -> dict:
        screens = {
            scene: {screen: [] for screen in SCREEN_POSITIONS}
            for scene in self.scene_order
        }
        for assignment in self.assignments:
            screens[assignment.scene][assignment.screen].append(assignment.frame_id)
        return {
            'show_id': self.show_id,
            'showbook_id': self.show_id,
            'scenes': [
                {'scene': scene, 'screens': screens[scene]} for scene in self.scene_order
            ],
        }


class ShowBookStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS show_books (
                show_id TEXT PRIMARY KEY,
                scene_order TEXT NOT NULL,
                assignments TEXT NOT NULL
            )
        ''')

    def save(self, book: ShowBook) -> ShowBook:
        previous = self.get(book.show_id)
        if previous is not None:
            if previous != book:
                raise FileExistsError('showbook_conflict')
            return previous
        self.db.execute(
            'INSERT INTO show_books (show_id, scene_order, assignments) VALUES (?, ?, ?)',
            (book.show_id, json.dumps(book.scene_order),
             json.dumps([asdict(assignment) for assignment in book.assignments])),
        )
        return book

    def get(self, show_id: str) -> ShowBook | None:
        row = self.db.execute(
            'SELECT scene_order, assignments FROM show_books WHERE show_id = ?', (show_id,)
        ).fetchone()
        if row is None:
            return None
        order, assignments = row
        return ShowBook(show_id, tuple(json.loads(order)), tuple(
            ScreenAssignment(**item) for item in json.loads(assignments)
        ))

    def require(self, show_id: str) -> ShowBook:
        book = self.get(show_id)
        if book is None:
            raise KeyError('unknown_show')
        return book


def release(db: sqlite3.Connection, show_id: str, scene_list: object) -> ShowBook:
    draft = parse_draft(show_id, scene_list)
    scenes = validate_scenes(draft)
    assignments = build_layout(scenes, FrameCatalog(db))
    return ShowBookStore(db).save(ShowBook(
        draft.show_id, tuple(scene.number for scene in scenes), assignments
    ))
