import sqlite3

from display.device import SimulatedDisplay
from display.receipts import PresentReceipt, ReceiptLedger
from display.session import ScreenStore
from program.layout import find_assignment, require_screen
from program.release import ShowBookStore


def present(db: sqlite3.Connection, show_id: str, screen: str, frame_id: str,
            operation_id: str) -> PresentReceipt:
    require_screen(screen)
    previous = ReceiptLedger(db).by_operation(operation_id)
    if previous is not None:
        if (previous.show_id, previous.screen, previous.frame_id) != (show_id, screen, frame_id):
            raise FileExistsError('operation_conflict')
        return previous

    book = ShowBookStore(db).require(show_id)
    assignment = find_assignment(book.assignments, screen, frame_id)
    sequence = ScreenStore(db).advance(show_id, assignment)
    receipt = PresentReceipt(operation_id, show_id, screen, frame_id, assignment.scene, sequence)
    return SimulatedDisplay(db).confirm_flip(receipt)
