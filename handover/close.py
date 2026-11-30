import sqlite3
from dataclasses import asdict, dataclass

from capture.requests import refresh_show_captures
from display.receipts import ReceiptLedger
from handover.books import BookStore, HandoverBook
from handover.capture_index import build_capture_index
from handover.display_index import build_display_index
from program.release import ShowBookStore


@dataclass(frozen=True, slots=True)
class CloseResult:
    book_id: str
    show_id: str
    pending: tuple[str, ...] = ()
    book: HandoverBook | None = None

    def view(self) -> dict:
        if self.book is None:
            return {'book_id': self.book_id, 'show_id': self.show_id,
                    'status': 'pending', 'pending': list(self.pending)}
        return {'book_id': self.book_id, 'show_id': self.show_id,
                'status': 'sealed', 'book': asdict(self.book)}


def close_show(db: sqlite3.Connection, show_id: str, book_id: str) -> CloseResult:
    ShowBookStore(db).require(show_id)
    books = BookStore(db)
    previous = books.find(book_id)
    if previous is not None:
        if previous.show_id != show_id:
            raise FileExistsError('book_conflict')
        if previous.book is not None:
            return CloseResult(book_id, show_id, book=previous.book)

    captures = build_capture_index(refresh_show_captures(db, show_id))
    if captures.pending:
        books.save_pending(book_id, show_id, captures.pending)
        return CloseResult(book_id, show_id, pending=captures.pending)

    display = build_display_index(ReceiptLedger(db).for_show(show_id))
    book = HandoverBook.from_indexes(book_id, show_id, display, captures)
    books.freeze(book)
    return CloseResult(book_id, show_id, book=book)
