import sqlite3

from handover.books import BookStore, HandoverBook


def read_book(db: sqlite3.Connection, book_id: str) -> HandoverBook:
    record = BookStore(db).find(book_id)
    if record is None or record.book is None:
        raise KeyError('unknown_book')
    return record.book
