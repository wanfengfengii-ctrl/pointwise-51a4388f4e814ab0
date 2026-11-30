import sqlite3

from display.session import ScreenStore
from program.layout import ScreenAssignment, find_assignment
from program.release import ShowBookStore


def stage(db: sqlite3.Connection, show_id: str, screen: str, frame_id: str) -> ScreenAssignment:
    book = ShowBookStore(db).require(show_id)
    assignment = find_assignment(book.assignments, screen, frame_id)
    ScreenStore(db).save_stage(show_id, assignment)
    return assignment
