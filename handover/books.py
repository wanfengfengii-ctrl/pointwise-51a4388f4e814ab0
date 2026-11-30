import json
import sqlite3
from dataclasses import asdict, dataclass

from handover.capture_index import CaptureIndex
from handover.display_index import DisplayEntry


@dataclass(frozen=True, slots=True)
class HandoverBook:
    book_id: str
    show_id: str
    display: dict[str, list[dict]]
    issued: list[dict]
    mixed: list[dict]

    @classmethod
    def from_indexes(cls, book_id: str, show_id: str, display: dict[str, list[DisplayEntry]],
                     captures: CaptureIndex) -> 'HandoverBook':
        return cls(
            book_id, show_id,
            {screen: [asdict(entry) for entry in entries] for screen, entries in display.items()},
            [record.view() for record in captures.issued],
            [record.view() for record in captures.mixed],
        )


@dataclass(frozen=True, slots=True)
class BookRecord:
    show_id: str
    pending: tuple[str, ...] = ()
    book: HandoverBook | None = None


class BookStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS handover_books (
                book_id TEXT PRIMARY KEY,
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                status TEXT NOT NULL CHECK (status IN ('pending', 'sealed')),
                body TEXT NOT NULL
            )
        ''')

    def save_pending(self, book_id: str, show_id: str, pending: tuple[str, ...]) -> None:
        self._save(book_id, show_id, 'pending', json.dumps(pending))

    def freeze(self, book: HandoverBook) -> None:
        self._save(book.book_id, book.show_id, 'sealed', json.dumps(asdict(book)))

    def _save(self, book_id: str, show_id: str, status: str, body: str) -> None:
        written = self.db.execute('''
            INSERT INTO handover_books (book_id, show_id, status, body) VALUES (?, ?, ?, ?)
            ON CONFLICT (book_id) DO UPDATE SET status = excluded.status, body = excluded.body
            WHERE handover_books.show_id = excluded.show_id AND handover_books.status = 'pending'
        ''', (book_id, show_id, status, body))
        if written.rowcount != 1:
            raise RuntimeError('handover book identity or state changed')

    def find(self, book_id: str) -> BookRecord | None:
        row = self.db.execute(
            'SELECT show_id, status, body FROM handover_books WHERE book_id = ?', (book_id,)
        ).fetchone()
        if row is None:
            return None
        show_id, status, body = row
        contents = json.loads(body)
        if status == 'sealed':
            return BookRecord(show_id, book=HandoverBook(**contents))
        return BookRecord(show_id, pending=tuple(contents))
